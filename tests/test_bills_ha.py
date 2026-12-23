"""Comparacao HA x EDP por periodo de leitura. Dados sinteticos."""
import datetime as dt
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "energy_analytics"))
import bills_ha as h  # noqa: E402

D0 = dt.date(2025, 1, 1)


def epoca(d):
    return (d - D0).days * 86400.0


def serie(dias, kwh_hora, primeira=0):
    return h.Serie([(t * 3600.0, kwh_hora) for t in range(primeira, dias * 24)])


def conta(ref, inicio, fim, consumo, injecao):
    return {"referencia": ref, "periodo": {"inicio": inicio, "fim": fim},
            "consumo_kwh": consumo, "injetado_mes_kwh": injecao}


class Comparar(unittest.TestCase):
    def test_hora_da_leitura_e_a_que_melhor_fecha_e_e_compartilhada(self):
        # consumo de cada hora diferente, para so' um corte fechar; leituras: 09h, 15h e 10h
        rnd = random.Random(7)
        cons = [(t * 3600.0, rnd.uniform(0, 3)) for t in range(30 * 24)]
        inj = [(t, 2 * v) for t, v in cons]
        t = [1 * 24 + 9, 11 * 24 + 15, 21 * 24 + 10]
        soma = lambda s, a, b: sum(v for _, v in s[a:b])
        contas = [conta(ref, ini, fim, soma(cons, a, b), soma(inj, a, b)) for ref, ini, fim, a, b in (
            ("2025-01", "2025-01-02", "2025-01-12", t[0], t[1]),
            ("2025-02", "2025-01-12", "2025-01-22", t[1], t[2]))]
        r = h.comparar(contas, h.Serie(cons), h.Serie(inj), epoca)
        self.assertEqual((r["2025-01"]["hora_inicio"], r["2025-01"]["hora_fim"]), (9, 15))
        self.assertEqual((r["2025-02"]["hora_inicio"], r["2025-02"]["hora_fim"]), (15, 10))
        self.assertAlmostEqual(r["2025-02"]["consumo"], soma(cons, t[1], t[2]), delta=0.05)

    def test_sem_dado_fica_em_branco_e_dado_parcial_entra(self):
        contas = [conta("2025-01", "2025-01-02", "2025-01-12", 240, 100),
                  conta("2025-03", "2025-02-20", "2025-03-20", 240, 100)]
        r = h.comparar(contas, serie(30, 1.0), serie(30, 1.0, primeira=5 * 24), epoca)
        self.assertNotIn("2025-03", r)
        self.assertEqual(r["2025-01"]["falhas"], 4)          # injecao comecou 4 dias depois
        self.assertIsNotNone(r["2025-01"]["injecao"])
        self.assertGreater(r["2025-01"]["consumo"], 0)

    def test_dia_sem_medicao_e_contado_como_falha(self):
        buraco = h.Serie([(t * 3600.0, 0.0 if 4 * 24 <= t < 6 * 24 else 1.0) for t in range(30 * 24)])
        r = h.comparar([conta("2025-01", "2025-01-02", "2025-01-12", 200, 0)], buraco, serie(30, 1.0), epoca)
        self.assertEqual(r["2025-01"]["falhas"], 2)


if __name__ == "__main__":
    unittest.main()
