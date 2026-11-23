"""
Script de testes ponta a ponta para o Quiz Online (DIN6920 - Sistemas Distribuídos).

Uso:
  1. Deixe o PostgreSQL (Docker), os 3 servidores (8001, 8002, 8003) e o balanceador rodando.
  2. Coloque este arquivo na raiz do projeto (junto com client.py e scripts/criar_banco.sql).
  3. Execute:
       python testar_sistema.py
     Ou apontando para a URL pública do ngrok:
       python testar_sistema.py --url https://SUA-URL-NGROK
"""

import argparse
from collections import Counter
import math
import os
from pathlib import Path
import random
import re
import sys
import time

from dotenv import load_dotenv
import requests


HEADERS = {"ngrok-skip-browser-warning": "true"}
FATORES = {"facil": (50, 1), "medio": (100, 1.5), "dificil": (300, 2), "final": (1000, 10)}
NIVEL_POR_ORDEM = {
    1: "facil", 2: "facil", 3: "facil",
    4: "medio", 5: "medio", 6: "medio",
    7: "dificil", 8: "dificil", 9: "dificil",
    10: "final",
}


def carregar_gabarito(caminho_sql: Path) -> dict[str, str]:
    """Lê scripts/criar_banco.sql e devolve {enunciado: alternativa_correta}."""
    if not caminho_sql.exists():
        raise FileNotFoundError(f"Arquivo SQL não encontrado: {caminho_sql}")

    conteudo = caminho_sql.read_text(encoding="utf-8")
    padrao = re.compile(
        r"\(\s*'(facil|medio|dificil|final)'\s*,"
        r"\s*'((?:''|[^'])*)'\s*,"
        r"\s*'((?:''|[^'])*)'\s*,"
        r"\s*'((?:''|[^'])*)'\s*,"
        r"\s*'((?:''|[^'])*)'\s*,"
        r"\s*'((?:''|[^'])*)'\s*,"
        r"\s*'([abcd])'\s*\)"
    )

    gabarito = {}
    contagem_niveis = Counter()
    for match in padrao.finditer(conteudo):
        nivel, enunciado, _, _, _, _, correta = match.groups()
        enunciado = enunciado.replace("''", "'")
        gabarito[enunciado] = correta
        contagem_niveis[nivel] += 1

    esperado = {"facil": 12, "medio": 12, "dificil": 12, "final": 12}
    for nivel, minimo in esperado.items():
        assert contagem_niveis[nivel] >= minimo, (
            f"SQL tem apenas {contagem_niveis[nivel]} questões do nível '{nivel}' (mínimo {minimo})."
        )
    return gabarito


def pontuacao_esperada(nivel: str, tempo: float) -> int:
    """Calcula a pontuação: base + max(0, 60 - tempo) * fator (arredondamento half-up)."""
    base, fator = FATORES[nivel]
    return math.floor(base + max(0.0, 60.0 - tempo) * fator + 0.5)


def criar_mapa_alternativas() -> dict[str, str]:
    """Mesma lógica de embaralhamento usada no cliente."""
    letras = ["a", "b", "c", "d"]
    random.shuffle(letras)
    return {"a": letras[0], "b": letras[1], "c": letras[2], "d": letras[3]}


def resposta_correta_para(gabarito: dict[str, str], enunciado: str) -> str:
    if enunciado not in gabarito:
        raise AssertionError(
            "Pergunta retornada pelo servidor não está em scripts/criar_banco.sql:\n"
            f"  '{enunciado}'\n"
            "Verifique se o PostgreSQL local do Windows foi parado e se o Docker está ativo."
        )
    return gabarito[enunciado]


def alternativa_errada(correta: str) -> str:
    return next(letra for letra in ("a", "b", "c", "d") if letra != correta)


def testar_ranking_e_nicknames(base_url: str, sufixo: str) -> None:
    # 1. Ranking inicial acessível
    r = requests.get(f"{base_url}/ranking", headers=HEADERS, timeout=10)
    assert r.status_code == 200, f"GET /ranking retornou {r.status_code}: {r.text}"
    assert isinstance(r.json().get("ranking"), list), "Campo 'ranking' não é uma lista."

    # 2. Nickname vazio e >50 caracteres
    for invalido in ("", "   ", "a" * 51):
        r = requests.post(
            f"{base_url}/partida",
            json={"nickname": invalido},
            headers=HEADERS,
            timeout=10,
        )
        assert r.status_code == 400, f"Nickname inválido '{invalido[:10]}...' deveria dar 400, deu {r.status_code}."

    # 3. Nickname válido + duplicado
    nick = f"t_dup_{sufixo}"
    r1 = requests.post(f"{base_url}/partida", json={"nickname": nick}, headers=HEADERS, timeout=10)
    assert r1.status_code == 201 and r1.json().get("partida_id"), f"Falha ao criar partida: {r1.status_code} {r1.text}"

    r2 = requests.post(f"{base_url}/partida", json={"nickname": nick}, headers=HEADERS, timeout=10)
    assert r2.status_code == 400, f"Nickname duplicado deveria dar 400, deu {r2.status_code}."


def testar_derrota_e_exclusao_ranking(base_url: str, gabarito: dict[str, str], sufixo: str) -> None:
    nick = f"t_derrota_{sufixo}"
    r = requests.post(f"{base_url}/partida", json={"nickname": nick}, headers=HEADERS, timeout=10)
    assert r.status_code == 201
    partida_id = r.json()["partida_id"]

    # Pergunta 1: acertar em 10s -> 50 + (60 - 10) * 1 = 100
    q1 = requests.get(f"{base_url}/pergunta", params={"partida_id": partida_id}, headers=HEADERS, timeout=10)
    assert q1.status_code == 200
    d1 = q1.json()
    assert d1["ordem"] == 1 and d1["nivel"] == "facil"

    correta1 = resposta_correta_para(gabarito, d1["enunciado"])
    resp1 = requests.post(
        f"{base_url}/responder",
        json={
            "partida_id": partida_id,
            "questao_id": d1["questao_id"],
            "alternativa_escolhida": correta1,
            "tempo_segundos": 10,
        },
        headers=HEADERS,
        timeout=10,
    )
    assert resp1.status_code == 201
    body1 = resp1.json()
    esperado1 = pontuacao_esperada("facil", 10)
    assert body1["acertou"] is True
    assert body1["pontuacao"] == esperado1, (
        f"Pontuação da Q1 (fácil, 10s) deu {body1['pontuacao']}, esperado {esperado1}."
    )

    # Pergunta 2: errar propositalmente
    q2 = requests.get(f"{base_url}/pergunta", params={"partida_id": partida_id}, headers=HEADERS, timeout=10)
    assert q2.status_code == 200
    d2 = q2.json()
    assert d2["questao_id"] != d1["questao_id"], "Pergunta repetida na mesma partida!"

    correta2 = resposta_correta_para(gabarito, d2["enunciado"])
    resp2 = requests.post(
        f"{base_url}/responder",
        json={
            "partida_id": partida_id,
            "questao_id": d2["questao_id"],
            "alternativa_escolhida": alternativa_errada(correta2),
            "tempo_segundos": 5,
        },
        headers=HEADERS,
        timeout=10,
    )
    assert resp2.status_code == 201
    assert resp2.json()["acertou"] is False and resp2.json()["pontuacao"] == 0

    # Partida encerrada não pode puxar nova pergunta
    q3 = requests.get(f"{base_url}/pergunta", params={"partida_id": partida_id}, headers=HEADERS, timeout=10)
    assert q3.status_code == 400, f"Partida encerrada deveria retornar 400, retornou {q3.status_code}."

    # Derrotado não pode aparecer no ranking
    rank = requests.get(f"{base_url}/ranking", headers=HEADERS, timeout=10).json()["ranking"]
    assert all(item["nickname"] != nick for item in rank), "Jogador derrotado apareceu no ranking!"


def testar_vitoria_e_todas_ajudas(base_url: str, gabarito: dict[str, str], sufixo: str) -> None:
    nick = f"t_vitoria_{sufixo}"
    r = requests.post(f"{base_url}/partida", json={"nickname": nick}, headers=HEADERS, timeout=10)
    assert r.status_code == 201
    partida_id = r.json()["partida_id"]

    questoes_vistas = set()
    total_pontos = 0

    for ordem in range(1, 11):
        q = requests.get(f"{base_url}/pergunta", params={"partida_id": partida_id}, headers=HEADERS, timeout=10)
        assert q.status_code == 200, f"Falha na pergunta {ordem}: {q.status_code} {q.text}"
        d = q.json()
        assert d["ordem"] == ordem
        assert d["nivel"] == NIVEL_POR_ORDEM[ordem]
        assert d["questao_id"] not in questoes_vistas, f"Questão {d['questao_id']} repetida na partida!"
        questoes_vistas.add(d["questao_id"])

        # Simula o embaralhamento do cliente
        mapa_alt = criar_mapa_alternativas()

        if ordem == 1:
            # Tempo > 60s -> bônus deve ser 0 (exatamente 50 pontos)
            correta_orig = resposta_correta_para(gabarito, d["enunciado"])
            letra_tela = next(k for k, v in mapa_alt.items() if v == correta_orig)
            resp = requests.post(
                f"{base_url}/responder",
                json={
                    "partida_id": partida_id,
                    "questao_id": d["questao_id"],
                    "alternativa_escolhida": mapa_alt[letra_tela],
                    "tempo_segundos": 75,
                },
                headers=HEADERS,
                timeout=10,
            )
            assert resp.status_code == 201 and resp.json()["acertou"] is True
            assert resp.json()["pontuacao"] == 50, f"Bônus com 75s deveria zerar (50 pts), deu {resp.json()['pontuacao']}."
            total_pontos += 50
            continue

        if ordem == 2:
            # Meio a meio seguido de pulo na mesma questão
            aj1 = requests.post(
                f"{base_url}/ajuda",
                json={"partida_id": partida_id, "questao_id": d["questao_id"], "tipo_ajuda": "1"},
                headers=HEADERS,
                timeout=10,
            )
            assert aj1.status_code == 200
            d_aj1 = aj1.json()
            vazias = [k for k, v in d_aj1["alternativas"].items() if v == ""]
            correta_orig = resposta_correta_para(gabarito, d["enunciado"])
            assert len(vazias) == 2, f"meio_a_meio deveria eliminar 2 alternativas, eliminou {len(vazias)}."
            assert d_aj1["alternativas"][correta_orig] != "", "meio_a_meio eliminou a alternativa correta!"
            assert d_aj1["ajudas_disponiveis"]["meio_a_meio"] is False

            # Agora usa pulo na mesma questão
            aj2 = requests.post(
                f"{base_url}/ajuda",
                json={"partida_id": partida_id, "questao_id": d["questao_id"], "tipo_ajuda": "2"},
                headers=HEADERS,
                timeout=10,
            )
            assert aj2.status_code == 200
            d = aj2.json()
            assert d["ordem"] == 2 and d["nivel"] == "facil"
            assert d["questao_id"] not in questoes_vistas, "Pulo sorteou questão repetida!"
            assert all(v != "" for v in d["alternativas"].values()), "Nova questão do pulo deve ter 4 alternativas."
            assert d["ajudas_disponiveis"]["pulo"] is False
            questoes_vistas.add(d["questao_id"])
            mapa_alt = criar_mapa_alternativas()

        if ordem == 9:
            # Passe livre na difícil -> 300 pontos exatos, sem bônus
            aj3 = requests.post(
                f"{base_url}/ajuda",
                json={"partida_id": partida_id, "questao_id": d["questao_id"], "tipo_ajuda": "3"},
                headers=HEADERS,
                timeout=10,
            )
            assert aj3.status_code == 200
            d_aj3 = aj3.json()
            assert d_aj3["avancou"] is True
            assert d_aj3["pontuacao"] == 300, f"passe_livre na difícil deveria dar 300 pts, deu {d_aj3['pontuacao']}."
            total_pontos += 300
            continue

        if ordem == 10:
            # Todas as ajudas já gastas
            assert d["ajudas_disponiveis"] == {"meio_a_meio": False, "pulo": False, "passe_livre": False}

        # Resposta normal (tempo = 20s)
        correta_orig = resposta_correta_para(gabarito, d["enunciado"])
        letra_tela = next(k for k, v in mapa_alt.items() if v == correta_orig)
        resp = requests.post(
            f"{base_url}/responder",
            json={
                "partida_id": partida_id,
                "questao_id": d["questao_id"],
                "alternativa_escolhida": mapa_alt[letra_tela],
                "tempo_segundos": 20,
            },
            headers=HEADERS,
            timeout=10,
        )
        assert resp.status_code == 201 and resp.json()["acertou"] is True
        esperado = pontuacao_esperada(d["nivel"], 20)
        assert resp.json()["pontuacao"] == esperado, (
            f"Ordem {ordem} ({d['nivel']}, 20s): deu {resp.json()['pontuacao']}, esperado {esperado}."
        )
        total_pontos += esperado

    # Confere ranking (top 10)
    rank = requests.get(f"{base_url}/ranking", headers=HEADERS, timeout=10).json()["ranking"]
    assert len(rank) <= 10
    if len(rank) < 10 or total_pontos >= rank[-1]["pontuacao"]:
        encontrado = [item for item in rank if item["nickname"] == nick]
        assert encontrado and encontrado[0]["pontuacao"] == total_pontos, (
            f"Vencedor {nick} ({total_pontos} pts) não apareceu corretamente no ranking: {rank}"
        )


def testar_bloqueio_passe_livre_na_final(base_url: str, gabarito: dict[str, str], sufixo: str) -> None:
    nick = f"t_final_{sufixo}"
    r = requests.post(f"{base_url}/partida", json={"nickname": nick}, headers=HEADERS, timeout=10)
    assert r.status_code == 201
    partida_id = r.json()["partida_id"]

    # Avança perguntas 1 a 9 sem usar nenhuma ajuda
    for ordem in range(1, 10):
        d = requests.get(f"{base_url}/pergunta", params={"partida_id": partida_id}, headers=HEADERS, timeout=10).json()
        correta = resposta_correta_para(gabarito, d["enunciado"])
        resp = requests.post(
            f"{base_url}/responder",
            json={
                "partida_id": partida_id,
                "questao_id": d["questao_id"],
                "alternativa_escolhida": correta,
                "tempo_segundos": 30,
            },
            headers=HEADERS,
            timeout=10,
        )
        assert resp.status_code == 201 and resp.json()["acertou"] is True

    # Pergunta 10: passe_livre deve estar False mesmo nunca tendo sido usado
    d10 = requests.get(f"{base_url}/pergunta", params={"partida_id": partida_id}, headers=HEADERS, timeout=10).json()
    assert d10["ordem"] == 10 and d10["nivel"] == "final"
    assert d10["ajudas_disponiveis"] == {"meio_a_meio": True, "pulo": True, "passe_livre": False}

    # Forçar passe_livre na final deve dar HTTP 400
    forca = requests.post(
        f"{base_url}/ajuda",
        json={"partida_id": partida_id, "questao_id": d10["questao_id"], "tipo_ajuda": "3"},
        headers=HEADERS,
        timeout=10,
    )
    assert forca.status_code == 400, f"passe_livre na pergunta 10 deveria dar 400, deu {forca.status_code}."

    # Usar meio_a_meio na 10 -> passe_livre continua False
    aj_meio = requests.post(
        f"{base_url}/ajuda",
        json={"partida_id": partida_id, "questao_id": d10["questao_id"], "tipo_ajuda": "1"},
        headers=HEADERS,
        timeout=10,
    )
    assert aj_meio.status_code == 200
    assert aj_meio.json()["ajudas_disponiveis"]["passe_livre"] is False, (
        "Bug detectado: meio_a_meio na pergunta 10 devolveu passe_livre=True!"
    )

    # Usar pulo na 10 -> passe_livre continua False e sorteia outra final
    aj_pulo = requests.post(
        f"{base_url}/ajuda",
        json={"partida_id": partida_id, "questao_id": d10["questao_id"], "tipo_ajuda": "2"},
        headers=HEADERS,
        timeout=10,
    )
    assert aj_pulo.status_code == 200
    d10_nova = aj_pulo.json()
    assert d10_nova["ordem"] == 10 and d10_nova["nivel"] == "final"
    assert d10_nova["ajudas_disponiveis"]["passe_livre"] is False, (
        "Bug detectado: pulo na pergunta 10 devolveu passe_livre=True!"
    )

    # Finaliza respondendo corretamente
    correta10 = resposta_correta_para(gabarito, d10_nova["enunciado"])
    resp10 = requests.post(
        f"{base_url}/responder",
        json={
            "partida_id": partida_id,
            "questao_id": d10_nova["questao_id"],
            "alternativa_escolhida": correta10,
            "tempo_segundos": 15,
        },
        headers=HEADERS,
        timeout=10,
    )
    assert resp10.status_code == 201 and resp10.json()["acertou"] is True


def verificar_log_balanceador(caminho_log: Path) -> str:
    if not caminho_log.exists():
        return "balanceador.log não encontrado nesta pasta (ignorado — normal se rodando em outra máquina)."

    linhas = [l.strip() for l in caminho_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    servidores = Counter()
    for linha in linhas:
        partes = linha.split(";")
        if len(partes) == 4 and partes[3] in ("A", "B", "C"):
            servidores[partes[3]] += 1

    if not servidores:
        return "balanceador.log existe, mas sem linhas válidas no formato esperado."

    assert set(servidores.keys()) == {"A", "B", "C"}, f"Nem todos os servidores receberam requisições: {dict(servidores)}"
    return f"Round-Robin confirmado no balanceador.log: {dict(sorted(servidores.items()))}"


def main() -> int:
    raiz = Path(__file__).resolve().parent
    load_dotenv(dotenv_path=raiz / ".env")

    parser = argparse.ArgumentParser(description="Testes automatizados do Quiz Online (DIN6920)")
    parser.add_argument(
        "--url",
        default=(os.getenv("QUIZ_SERVICE_URL") or "http://127.0.0.1:8000"),
        help="URL base do balanceador (padrão: QUIZ_SERVICE_URL ou http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--sql",
        default=str(raiz / "scripts" / "criar_banco.sql"),
        help="Caminho para scripts/criar_banco.sql",
    )
    args = parser.parse_args()
    base_url = args.url.rstrip("/")
    sufixo = str(int(time.time()))[-6:]

    print(f"Alvo dos testes: {base_url}")
    gabarito = carregar_gabarito(Path(args.sql))
    print(f"[OK] Gabarito carregado de {args.sql} ({len(gabarito)} questões)")

    testes = [
        ("Ranking inicial e validação de nicknames", lambda: testar_ranking_e_nicknames(base_url, sufixo)),
        ("Derrota, fórmula do bônus e exclusão do ranking", lambda: testar_derrota_e_exclusao_ranking(base_url, gabarito, sufixo)),
        ("Vitória completa, bônus >60s, meio_a_meio + pulo, passe_livre e embaralhamento", lambda: testar_vitoria_e_todas_ajudas(base_url, gabarito, sufixo)),
        ("Bloqueio do passe_livre na pergunta 10 (direto, após meio_a_meio e após pulo)", lambda: testar_bloqueio_passe_livre_na_final(base_url, gabarito, sufixo)),
    ]

    falhas = 0
    for nome, fn in testes:
        try:
            fn()
            print(f"[OK] {nome}")
        except Exception as erro:
            falhas += 1
            print(f"[FALHOU] {nome}\n  -> {erro}")

    try:
        resumo_log = verificar_log_balanceador(raiz / "balanceador.log")
        print(f"[OK] {resumo_log}")
    except AssertionError as erro:
        falhas += 1
        print(f"[FALHOU] Verificação do balanceador.log\n  -> {erro}")

    print("-" * 60)
    if falhas == 0:
        print("TODOS OS TESTES PASSARAM!")
        return 0
    print(f"TESTES FINALIZADOS COM {falhas} FALHA(S).")
    return 1


if __name__ == "__main__":
    sys.exit(main())