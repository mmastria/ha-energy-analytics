import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "energy_analytics"))
import control_calc as c  # noqa: E402
import rules  # noqa: E402

REG = rules.defaults()
AC = 10 / 100 * (0.957 ** 0.5) * 0.902          # acPct do plano oficial


def perfil(consumo=1.0, sr=6):
    return {"L": {m: [consumo] * 24 for m in range(1, 13)}, "sr": {m: sr for m in range(1, 13)}}


def em(h, mes=7):
    return dt.datetime(2026, mes, 10, h, 30)


class Sd(unittest.TestCase):
    def test_previsao_forte_chega_ao_minimo(self):
        self.assertEqual(c.sd(REG, (20, 20)), 5)

    def test_previsao_fraca_sobe_o_piso(self):
        # Fd = .75*2 + .25*4 = 2.5; R0 = 2.5/1.2; Sd = 95 - R0*pctIn
        esperado = 95 - 2.5 / 1.2 * (0.957 ** 0.5) * 10
        self.assertAlmostEqual(c.sd(REG, (2, 4)), esperado, 6)

    def test_sem_previsao_nao_descarrega(self):
        self.assertEqual(c.sd(REG, None), 95)


class Piso(unittest.TestCase):
    def test_dia_vale_soc_meta(self):
        for h in range(6, 18):
            p = c.piso(em(h), REG, perfil(), (20, 20), (20, 20))
            self.assertEqual((p["fase"], p["piso"]), ("dia", 95), h)

    def test_noite_comeca_trancada_e_afunda_hora_a_hora(self):
        # consumo 1 kWh/h, nascer do sol 6h, Sd=5: so a partir das 22h o piso fica abaixo de 95
        pisos = {h: c.piso(em(h), REG, perfil(), (20, 20), (20, 20))["piso"] for h in (18, 19, 20, 21, 22, 23)}
        for h in (18, 19, 20, 21):
            self.assertEqual(pisos[h], 95, h)
        self.assertAlmostEqual(pisos[22], 5 + 6 / AC + 1 / AC, 6)   # h=22: t=23 (1 h restante) + cauda 6 h
        self.assertAlmostEqual(pisos[23], 5 + 6 / AC, 6)            # h=23: t=24 (so a cauda)

    def test_madrugada_usa_previsao_de_hoje(self):
        p = c.piso(em(2), REG, perfil(), (20, 20), (0, 0))           # hoje forte, amanha fraco
        self.assertEqual(p["fase"], "noite")
        self.assertAlmostEqual(p["piso"], 5 + 3 / AC, 6)             # t=3 .. sr=6 -> 3 h

    def test_ultima_hora_da_madrugada_vale_sd(self):
        p = c.piso(em(5), REG, perfil(), (20, 20), (20, 20))
        self.assertAlmostEqual(p["piso"], 5, 6)                      # t=6 == sr

    def test_previsao_fraca_de_amanha_mantem_tudo_trancado(self):
        for h in range(18, 24):
            self.assertEqual(c.piso(em(h), REG, perfil(), (20, 20), (0, 0))["piso"], 95, h)

    def test_inicio_da_descarga_antecipado_nao_muda_a_trava(self):
        reg = {**REG, "inicio_descarga": 17}
        self.assertEqual(c.piso(em(17), reg, perfil(), (20, 20), (20, 20))["fase"], "noite")
        self.assertEqual(c.piso(em(16), reg, perfil(), (20, 20), (20, 20))["fase"], "dia")

    def test_sem_perfil_do_mes(self):
        p = c.piso(em(22), REG, {"L": {}, "sr": {}}, (20, 20), (20, 20))
        self.assertEqual((p["fase"], p["piso"]), ("sem_dados", 95))

    def test_virada_de_mes_usa_o_perfil_do_mes_seguinte(self):
        per = perfil()
        per["L"][8] = [0.3] * 24
        per["sr"][8] = 7
        p = c.piso(dt.datetime(2026, 7, 31, 23, 30), REG, per, (20, 20), (20, 20))
        self.assertAlmostEqual(p["piso"], 5 + 7 * 0.3 / AC, 6)


class Arredondamento(unittest.TestCase):
    def test_para_cima_no_passo_de_decimo(self):
        self.assertEqual(c.piso_arredondado(84.41), 84.5)
        self.assertEqual(c.piso_arredondado(84.4), 84.4)
        self.assertEqual(c.piso_arredondado(5), 5)


class Perfil(unittest.TestCase):
    def test_perfil_de_horas(self):
        # 2 dias de janeiro: consumo = rede - injetado (sem bateria), solar so' das 9 as 14h
        h = []
        for _ in range(2):
            for k in range(24):
                sol = 1.0 if 9 <= k < 15 else 0.0
                h.append([2.0, 0.0, sol, 0.0, 0.0, 0.0])
        p = c.perfil_de_horas("2026-01-01", h, 0.9)
        self.assertEqual(p["sr"][1], 9)
        self.assertEqual(p["L"][1][0], 2.0)
        self.assertAlmostEqual(p["L"][1][10], 2.0 + 0.9 * 1.0, 6)


if __name__ == "__main__":
    unittest.main()
