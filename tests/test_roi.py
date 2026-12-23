"""Retorno do investimento. Dados e valores sinteticos."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "energy_analytics"))
import roi  # noqa: E402

INV = {"data": "2030-12", "geracao": 1000.0, "armazenamento": 500.0}


def conta(ref, rede=100.0, total=50.0, injetado=20.0):
    return {"referencia": ref, "consumo_kwh": rede, "total": total, "injetado_mes_kwh": injetado,
            "tarifas": {"te_com_tributos": 0.6, "tusd_com_tributos": 0.4},
            "valores": {"consumo": 100.0, "injecao": -60.0}}


class Roi(unittest.TestCase):
    def test_conta_sem_sistema_soma_o_autoconsumo_e_os_itens_fixos(self):
        sem, casa = roi.conta_sem_sistema(conta("2031-01"), 300.0, 30.0, 20.0)
        self.assertEqual(casa, 100 + (300 + 20 - 30 - 20))
        self.assertAlmostEqual(sem, casa * 1.0 + (50.0 - 40.0))

    def test_economia_paga_geracao_antes_do_armazenamento(self):
        meses = [f"2031-{m:02d}" for m in range(1, 7)]
        zero = {m: 0.0 for m in meses}
        r = roi.calcular(INV, [conta(m) for m in meses], {m: (300.0, 30.0, 20.0) for m in meses}, zero)
        self.assertAlmostEqual(r["2031-01"]["economia"], 330.0)      # 370 + 10 - 50
        self.assertAlmostEqual(r["2031-03"]["geracao"]["falta"], 10.0)
        self.assertAlmostEqual(r["2031-03"]["armazenamento"]["falta"], 500.0)
        self.assertEqual(r["2031-04"]["geracao"]["falta"], 0.0)
        self.assertAlmostEqual(r["2031-04"]["armazenamento"]["falta"], 180.0)
        self.assertEqual(r["2031-01"]["geracao"]["previsao"], "2031-04")
        self.assertEqual(r["2031-01"]["armazenamento"]["previsao"], "2031-05")

    def test_investimento_e_economia_corrigidos_pela_inflacao(self):
        m = ["2031-01", "2031-02"]
        r = roi.calcular(INV, [conta(x) for x in m], {x: (100.0, 0.0, 0.0) for x in m},
                         {x: 0.01 for x in m})
        u = r["2031-02"]
        self.assertAlmostEqual(u["geracao"]["corrigido"], 1020.1)
        self.assertAlmostEqual(u["acumulada_ipca"], 140 * 1.01 + 140)
        self.assertAlmostEqual(u["geracao"]["falta"], 1020.1 - u["acumulada_ipca"])

    def test_mes_sem_geracao_antes_do_sistema_so_corrige_e_buraco_depois_encerra(self):
        m = ["2031-01", "2031-02", "2031-03"]
        r = roi.calcular(INV, [conta(x) for x in m], {"2031-02": (300.0, 0.0, 0.0)}, {x: 0.01 for x in m})
        self.assertEqual(list(r), ["2030-12", "2031-01", "2031-02"])
        self.assertIsNone(r["2031-01"]["economia"])
        self.assertAlmostEqual(r["2031-01"]["geracao"]["falta"], 1010.0)

    def test_conta_nova_antes_do_ipca_usa_a_media_e_se_ajusta_depois(self):
        m = ["2031-01", "2031-02"]
        contas, medidas = [conta(x) for x in m], {x: (100.0, 0.0, 0.0) for x in m}
        r = roi.calcular(INV, contas, medidas, {"2031-01": 0.01})
        self.assertTrue(r["2031-02"]["ipca_provisorio"])
        self.assertAlmostEqual(r["2031-02"]["geracao"]["corrigido"], 1020.1)
        r = roi.calcular(INV, contas, medidas, {"2031-01": 0.01, "2031-02": 0.0})
        self.assertFalse(r["2031-02"]["ipca_provisorio"])
        self.assertAlmostEqual(r["2031-02"]["geracao"]["corrigido"], 1010.0)

    def test_aviso_quando_o_calculo_nao_alcanca_a_ultima_conta(self):
        contas = [conta("2031-01"), conta("2031-03")]
        self.assertIn("02/2031", roi.aviso_parada(contas, {"2031-01": {}}))
        self.assertIsNone(roi.aviso_parada(contas, {"2031-03": {}}))

    def test_ipca_guardado(self):
        with tempfile.TemporaryDirectory() as pasta:
            self.assertEqual(roi.ler_ipca(pasta), {})
            roi.guardar_ipca(pasta, {"2031-01": 0.01})
            self.assertEqual(roi.ler_ipca(pasta), {"2031-01": 0.01})

    def test_sgs(self):
        self.assertEqual(roi.ler_sgs([{"data": "01/02/2031", "valor": "0.80"}]), {"2031-02": 0.008})


if __name__ == "__main__":
    unittest.main()
