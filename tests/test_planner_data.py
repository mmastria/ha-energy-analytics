"""Testes das funcoes puras de planner_data. Dados 100% sinteticos."""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "energy_analytics"))
import holidays as hol  # noqa: E402
import planner_data as pd  # noqa: E402

D = dt.date


def _conta(ref, ini, fim, kwh=500.0, inj=300.0, c=1.0, i=0.8, bc=0.0, bi=0.0, cip=20.0):
    """Conta sintetica com os campos que o planner consome (formato do contas.json)."""
    consumo = kwh * c + kwh * bc
    cred = -(inj * i) - inj * bi
    total = round(consumo + cred + cip, 2)
    return {
        "referencia": ref,
        "periodo": {"inicio": ini, "fim": fim,
                    "dias": (D.fromisoformat(fim) - D.fromisoformat(ini)).days},
        "consumo_kwh": kwh, "injetado_kwh": inj,
        "tarifas": {"te_com_tributos": c / 2, "tusd_com_tributos": c / 2,
                    "credito_te_com_tributos": i / 2, "credito_tusd_com_tributos": i / 2},
        "valores": {"consumo": kwh * c, "injecao": -(inj * i), "bandeira": kwh * bc,
                    "bandeira_injetada": -(inj * bi), "cip": cip, "deducoes": 0,
                    "encargos": 0, "outros": 0},
        "total": total, "validacao": {"ok": True, "observacoes": []},
    }


class SlotsDoDia(unittest.TestCase):
    LO = 1_000_000.0

    def _ts(self, h, m):
        return self.LO + h * 3600 + m * 60

    def test_cinco_minutos_viram_slots_de_meia_hora(self):
        rows = [(0, self._ts(0, m), 0.1) for m in range(0, 40, 5)]
        rows += [(2, self._ts(0, 35), 0.4)]
        slots, ate = pd.slots_do_dia(rows, [], self.LO)
        self.assertEqual(len(slots), 48)
        self.assertAlmostEqual(slots[0][0], 0.6)
        self.assertAlmostEqual(slots[1][0], 0.2)
        self.assertAlmostEqual(slots[1][2], 0.4)
        self.assertIsNone(slots[2])
        self.assertEqual(ate, 40)

    def test_soc_e_a_media_do_slot_e_delta_negativo_vira_zero(self):
        rows = [(4, self._ts(1, 0), -2.0), (4, self._ts(1, 5), 0.5), (0, self._ts(1, 0), None)]
        soc = [(self._ts(1, 0), 80.0), (self._ts(1, 5), 90.0), (self._ts(1, 10), None)]
        slots, ate = pd.slots_do_dia(rows, soc, self.LO)
        self.assertEqual(slots[2], [0.0, 0.0, 0.0, 0.0, 0.5, 85.0])
        self.assertEqual(ate, 70)

    def test_dia_sem_nenhuma_linha(self):
        slots, ate = pd.slots_do_dia([], [], self.LO)
        self.assertEqual(slots, [None] * 48)
        self.assertEqual(ate, 0)

    def test_linha_de_outro_dia_nao_entra(self):
        slots, ate = pd.slots_do_dia([(0, self.LO - 300, 1.0), (0, self.LO + 86400, 1.0)], [], self.LO)
        self.assertEqual(slots, [None] * 48)
        self.assertEqual(ate, 0)


class DiasAnteriores(unittest.TestCase):
    LO = 1_000_000.0

    def test_linha_de_uma_hora_divide_em_duas_meias_horas(self):
        slots, ate = pd.slots_do_dia([(0, self.LO + 3600, 2.0)], [(self.LO + 3600, 80.0)], self.LO, minutos=60)
        self.assertEqual(slots[2], [1.0, 0.0, 0.0, 0.0, 0.0, 80.0])
        self.assertEqual(slots[3], [1.0, 0.0, 0.0, 0.0, 0.0, 80.0])
        self.assertEqual(ate, 120)

    def _fonte(self, rows, minutos):
        slots, ate = pd.slots_do_dia(rows, [], self.LO, minutos)
        return slots, ate, pd.cobertura(rows, self.LO, minutos)

    def _cinco(self, cols):
        return [(c, self.LO + m * 60, 0.1) for m in range(0, 1440, 5) for c in cols]

    def _horas(self, cols):
        return [(c, self.LO + h * 3600, 1.2) for h in range(24) for c in cols]

    def test_cobertura_conta_cada_sensor_em_cada_meia_hora(self):
        rows = [(0, self.LO, 1.0), (0, self.LO + 300, 1.0), (2, self.LO, 1.0), (2, self.LO - 300, 1.0), (1, self.LO, None)]
        self.assertEqual(pd.cobertura(rows, self.LO, 5), 2)
        self.assertEqual(pd.cobertura([(0, self.LO, 1.0)], self.LO, 60), 2)

    def test_hoje_usa_sempre_os_cinco_minutos(self):
        curto, longo = self._fonte(self._cinco([0])[:6], 5), self._fonte(self._horas([0]), 60)
        self.assertEqual(pd.melhor_dia(curto, longo, passado=False), (curto[0], 30, "5min"))

    def test_dia_passado_sem_cinco_minutos_usa_as_horas(self):
        curto, longo = self._fonte([], 5), self._fonte(self._horas([0, 1]), 60)
        self.assertEqual(pd.melhor_dia(curto, longo, passado=True), (longo[0], 1440, "1h"))

    def test_sensor_que_falta_nos_cinco_minutos_manda_usar_as_horas(self):
        # solar ja' tinha linhas de 5 min, a rede ainda nao: nao pode mostrar rede zerada
        curto, longo = self._fonte(self._cinco([2]), 5), self._fonte(self._horas([0, 2]), 60)
        self.assertEqual(pd.melhor_dia(curto, longo, passado=True), (longo[0], 1440, "1h"))

    def test_dia_passado_prefere_a_fonte_fina_quando_ela_cobre_o_mesmo(self):
        curto, longo = self._fonte(self._cinco([0, 2]), 5), self._fonte(self._horas([0, 2]), 60)
        self.assertEqual(pd.melhor_dia(curto, longo, passado=True), (curto[0], 1440, "5min"))

    def test_dia_passado_sem_nada_fica_vazio(self):
        vazio = self._fonte([], 5)
        self.assertEqual(pd.melhor_dia(vazio, vazio, passado=True), (vazio[0], 0, "5min"))


class Periodo(unittest.TestCase):
    LO = 1_000_000.0

    def test_separa_as_linhas_por_dia(self):
        los = [self.LO, self.LO + 86400, self.LO + 2 * 86400]
        rows = [(0, self.LO - 300, 1.0), (0, self.LO, 2.0), (1, self.LO + 86400 + 60, 3.0),
                (0, self.LO + 3 * 86400, 4.0)]
        dias = pd.por_dia(rows, los, 1)
        self.assertEqual(dias, [[(0, self.LO, 2.0)], [(1, self.LO + 86400 + 60, 3.0)], []])

    def test_curva_de_soc_fica_no_meio_de_cada_linha(self):
        soc = [(self.LO, 50.0), (self.LO + 300, 51.04), (self.LO + 600, None), (self.LO + 86400, 9.0)]
        self.assertEqual(pd.serie_soc(soc, self.LO, 5), [[2.5, 50.0], [7.5, 51.0]])
        self.assertEqual(pd.serie_soc([(self.LO + 3600, 80.0)], self.LO, 60), [[90, 80.0]])


class Horas(unittest.TestCase):
    def test_horas_ok(self):
        rows = [(c, h, 1.0 + c) for h in range(48) for c in range(5)]
        h, gaps = pd.horas_de_deltas(rows, D(2026, 12, 1), 2)
        self.assertEqual(len(h), 48)
        self.assertEqual(h[0], [1.0, 2.0, 3.0, 4.0, 5.0, 0.0])
        self.assertEqual(gaps, [])

    def test_horas_gap(self):
        # falta a hora 03 do 2o dia (indice 24+3) em todas as colunas
        rows = [(c, h, 1.0) for h in range(48) if h != 27 for c in range(5)]
        h, gaps = pd.horas_de_deltas(rows, D(2026, 12, 1), 2)
        self.assertEqual(h[27], [0.0] * 6)
        self.assertEqual(gaps, ["2026-12-02"])

    def test_delta_negativo_vira_zero_e_backup_soma(self):
        rows = [(c, h, 1.0) for h in range(24) for c in range(5)]
        rows += [(0, 5, -3.0)]  # duplicata negativa substitui? -> a ultima vence
        rows = [r for r in rows if not (r[0] == 0 and r[1] == 5)] + [(0, 5, -3.0)]
        rows += [(5, 7, 0.25), (5, 7, 0.5)]  # dois circuitos de backup somam
        h, _ = pd.horas_de_deltas(rows, D(2026, 12, 1), 1)
        self.assertEqual(h[5][0], 0.0)
        self.assertEqual(h[7][5], 0.75)

    def test_futuro_nao_e_gap(self):
        rows = [(c, h, 1.0) for h in range(10) for c in range(5)]
        h, gaps = pd.horas_de_deltas(rows, D(2026, 12, 1), 1, ate_idx=10)
        self.assertEqual(gaps, [])
        self.assertEqual(h[20], [0.0] * 6)


class Previsoes(unittest.TestCase):
    def setUp(self):
        # novembro e dezembro: ceu limpo do mes = 30 (3o maior dia)
        self.solar = {D(2026, m, d): 30.0 for m in (11, 12) for d in range(1, 29)}
        # pares reais (P10=10, P50=15) para estimar a razao
        self.attr = [(D(2026, 11, d), 10.0, 15.0) for d in (10, 11, 12)]
        self.attr.append((D(2026, 11, 13), 18.0, 27.0))  # faixa .6-.8, razao 1,5
        self.attr.append((D(2026, 12, 15), 11.44, 25.3))

    def test_previsao_troca_solcast(self):
        # state 10,0 num dia ANTES da troca (snapshot 23/11 -> dia 24/11): era P10
        stat = [(D(2026, 11, 24), 10.0), (D(2026, 12, 15), 25.3)]
        out = pd.previsoes(stat, self.attr, self.solar, [D(2026, 11, 24), D(2026, 12, 15)])
        self.assertEqual(out[0][0], 10.0)
        self.assertGreater(out[0][1], out[0][0])
        self.assertEqual(out[0][2], "estado")
        self.assertEqual(out[1], [11.44, 25.3, "attrs"])

    def test_previsao_state_pos_troca_e_p50(self):
        # snapshot 25/11 -> dia 26/11 sem atributos: state = P50, P10 estimado abaixo
        out = pd.previsoes([(D(2026, 11, 26), 20.0)], self.attr, self.solar, [D(2026, 11, 26)])
        self.assertEqual(out[0][1], 20.0)
        self.assertLess(out[0][0], 20.0)
        self.assertEqual(out[0][2], "estado")

    def test_previsao_ausente(self):
        stat = [(D(2026, 11, 20), 8.0), (D(2026, 11, 21), 12.0), (D(2026, 11, 22), 10.0)]
        out = pd.previsoes(stat, [], self.solar, [D(2026, 11, 23)])
        self.assertEqual(out[0][0], 10.0)  # mediana do mes
        self.assertEqual(out[0][2], "mediana")

    def test_previsao_nada_conhecido(self):
        out = pd.previsoes([], [], {}, [D(2026, 11, 23)])
        self.assertEqual(out, [[0.0, 0.0, "mediana"]])


class DiaUtil(unittest.TestCase):
    def test_dia_util(self):
        self.assertFalse(hol.dia_util(D(2026, 12, 25)))
        self.assertTrue(hol.dia_util(D(2026, 12, 17)))
        self.assertFalse(hol.dia_util(D(2026, 2, 17)))   # carnaval
        self.assertTrue(hol.dia_util(D(2026, 9, 1)))     # terça comum: sem feriado municipal de SP
        self.assertFalse(hol.dia_util(D(2026, 7, 9)))    # Revolução Constitucionalista (SP)
        self.assertFalse(hol.dia_util(D(2027, 1, 25)))   # aniversário da cidade de São Paulo
        self.assertFalse(hol.dia_util(D(2026, 4, 3)))    # sexta santa
        self.assertFalse(hol.dia_util(D(2026, 6, 4)))    # corpus christi
        self.assertFalse(hol.dia_util(D(2026, 12, 19)))  # sabado
        self.assertIs(pd.dia_util, hol.dia_util)


class Custo(unittest.TestCase):
    def _dias(self, a, b):
        return [a + dt.timedelta(n) for n in range((b - a).days + 1)]

    def test_custo_emprestado(self):
        # conta cobre 2026-01-26 (ini, exclusivo) .. 2026-02-25; janeiro inteiro e' emprestado
        c = _conta("2026-02", "2026-01-26", "2026-02-25")
        dias = self._dias(D(2026, 1, 1), D(2026, 1, 31))
        cost, fixed, borrowed = pd.custo_por_dia([c], {}, dias)
        # 1..26/01 (26 dias) emprestados + 27..31/01 (5 dias) dentro da conta? nao: inicio+1 = 27/01
        self.assertEqual(borrowed, 26)
        self.assertEqual(len(cost), 31)
        self.assertEqual(cost[0][:2], [1.0, 1.0])
        self.assertEqual(cost[0][2], 1.0)

    def test_custo_emprestado_mes_inteiro(self):
        c = _conta("2026-02", "2026-02-01", "2026-02-28")
        dias = self._dias(D(2026, 1, 1), D(2026, 1, 31))
        cost, fixed, borrowed = pd.custo_por_dia([c], {}, dias)
        self.assertEqual(borrowed, 31)
        self.assertTrue(all(x[0] == 1.0 and x[1] == 1.0 for x in cost))
        self.assertAlmostEqual(cost[0][2], 1.0)   # preco da primeira conta
        self.assertAlmostEqual(cost[0][3], 0.8)
        self.assertGreater(fixed, 0)

    def test_custo_depois_da_ultima(self):
        c = _conta("2026-02", "2026-01-31", "2026-02-28", c=1.5)
        dias = self._dias(D(2026, 3, 1), D(2026, 3, 10))
        cost, _f, borrowed = pd.custo_por_dia([c], {}, dias)
        self.assertEqual(borrowed, 10)
        self.assertAlmostEqual(cost[3][2], 1.5)

    def test_custo_calibracao(self):
        c = _conta("2026-02", "2026-01-31", "2026-02-10", kwh=500.0, inj=300.0)
        dias = self._dias(D(2026, 2, 1), D(2026, 2, 10))
        ha = {d: (60.0, 36.0) for d in dias}   # 600 kWh e 360 kWh no periodo
        cost, _f, borrowed = pd.custo_por_dia([c], ha, dias)
        self.assertEqual(borrowed, 0)
        self.assertAlmostEqual(cost[0][0], 500 / 600, places=4)
        self.assertAlmostEqual(cost[0][1], 300 / 360, places=4)

    def test_custo_calibracao_incompleta_nao_calibra(self):
        c = _conta("2026-02", "2026-01-31", "2026-02-10")
        dias = self._dias(D(2026, 2, 1), D(2026, 2, 10))
        ha = {d: (60.0, 36.0) for d in dias[:5]}   # HA so' tem metade do periodo
        cost, _f, _b = pd.custo_por_dia([c], ha, dias)
        self.assertEqual(cost[0][:2], [1.0, 1.0])

    def test_bandeira_e_fixo(self):
        c = _conta("2026-02", "2026-01-31", "2026-03-02", kwh=400.0, inj=100.0, bc=0.02, bi=0.01, cip=30.0)
        dias = self._dias(D(2026, 2, 1), D(2026, 2, 10))
        cost, fixed, _b = pd.custo_por_dia([c], {}, dias)
        self.assertAlmostEqual(cost[0][4], 0.02, places=5)
        self.assertAlmostEqual(cost[0][5], 0.01, places=5)
        self.assertAlmostEqual(fixed, 30.0 / 30 * 10, places=2)  # 30 dias de conta, 10 no periodo

    def test_contas_ausentes(self):
        cost, fixed, borrowed = pd.custo_por_dia([], {}, self._dias(D(2026, 1, 1), D(2026, 1, 5)))
        self.assertIsNone(cost)
        self.assertIsNone(fixed)
        self.assertEqual(borrowed, 0)


class AvisoEContas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_aviso_contas_ausentes(self):
        a = pd.aviso_contas(contas=[], erro="ausente", borrowed=0, n=5)
        self.assertIn("kWh", a)
        self.assertIn("contas.json", a)

    def test_aviso_sem_contas_validas(self):
        self.assertIn("Nenhuma conta", pd.aviso_contas(contas=[], erro=None, borrowed=0, n=5))

    def test_aviso_emprestado_e_falhas(self):
        a = pd.aviso_contas(contas=[{}], erro=None, borrowed=12, n=30, falhas=[{"arquivo": "2026-01"}])
        self.assertIn("12 de 30 dias", a)
        self.assertIn("1 arquivo", a)

    def test_sem_aviso(self):
        self.assertIsNone(pd.aviso_contas(contas=[{}], erro=None, borrowed=0, n=30))

    def _grava(self, txt):
        p = os.path.join(self.tmp, "contas.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)

    def test_ler_contas_ausente(self):
        contas, falhas, erro = pd.ler_contas(self.tmp)
        self.assertEqual(contas, [])
        self.assertIsNotNone(erro)

    def test_ler_contas_corrompido(self):
        self._grava("{nao e json")
        contas, _f, erro = pd.ler_contas(self.tmp)
        self.assertEqual(contas, [])
        self.assertIsNotNone(erro)

    def test_ler_contas_estrutura_errada(self):
        self._grava(json.dumps({"contas": "x"}))
        self.assertIsNotNone(pd.ler_contas(self.tmp)[2])
        self._grava(json.dumps([1, 2]))
        self.assertIsNotNone(pd.ler_contas(self.tmp)[2])

    def test_ler_contas_ok_e_descarta_invalidas(self):
        boa = _conta("2026-02", "2026-01-31", "2026-02-28")
        ruim = {"referencia": "2026-03"}  # sem periodo/tarifas
        self._grava(json.dumps({"contas": [boa, ruim], "falhas": [{"arquivo": "2026-04"}]}))
        contas, falhas, erro = pd.ler_contas(self.tmp)
        self.assertIsNone(erro)
        self.assertEqual([c["referencia"] for c in contas], ["2026-02"])
        self.assertEqual(len(falhas), 2)   # a do indice + a conta descartada

    def test_custo_nao_levanta_com_conta_estranha(self):
        # defesa em profundidade: custo_por_dia ignora contas sem campos
        cost, fixed, b = pd.custo_por_dia([{"referencia": "x"}], {}, [D(2026, 1, 1)])
        self.assertIsNone(cost)


import edp_reader  # noqa: E402

FIX_XML = os.path.join(os.path.dirname(__file__), "fixtures", "nf3e_sintetica.xml")


class ContratoLeitorPlanner(unittest.TestCase):
    """edp_reader.gravar -> planner_data.ler_contas -> custo_por_dia: renomear um campo quebra aqui."""

    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta, True)
        shutil.copy(FIX_XML, os.path.join(self.pasta, "2026-11.xml"))
        edp_reader.gravar(self.pasta)

    def test_conta_sintetica_chega_ao_custo(self):
        contas, falhas, erro = pd.ler_contas(self.pasta)
        self.assertIsNone(erro)
        self.assertEqual(falhas, [])
        self.assertEqual([c["referencia"] for c in contas], ["2026-11"])
        dias = [D(2026, 11, 10), D(2026, 11, 20)]
        cost, fixed, borrowed = pd.custo_por_dia(contas, {}, dias)
        self.assertIsNotNone(cost)
        self.assertEqual(borrowed, 0)
        self.assertEqual(len(cost), 2)
        fg, fx, c, i, bc, bi = cost[0]
        self.assertEqual((fg, fx), (1.0, 1.0))           # sem HA cobrindo o periodo: fator neutro
        self.assertAlmostEqual(c, 0.42655 + 0.60267, places=4)   # TE + TUSD com tributos
        self.assertAlmostEqual(i, 0.42654 + 0.37543, places=4)   # creditos TE + TUSD (positivos)
        self.assertEqual((bc, bi), (0.0, 0.0))
        # fixo = total - energia (consumo 489.91 + injecao -267.85 com sinal) = 20.00 (CIP) em 29 dias
        self.assertAlmostEqual(fixed, 2 * 20.0 / 29, places=2)

    def test_creditos_chegam_negativos_em_valores(self):
        contas, _, _ = pd.ler_contas(self.pasta)
        v = contas[0]["valores"]
        self.assertLess(v["injecao"], 0)
        self.assertGreater(v["consumo"], 0)
        self.assertGreater(contas[0]["tarifas"]["credito_te_com_tributos"], 0)


class MontarPayload(unittest.TestCase):
    CHAVES = {"d0", "n", "h", "fc", "util", "cost", "fixed", "bills_used", "borrowed_days",
              "gaps", "aviso_contas"}

    def _args(self, contas, erro=None):
        d0, n = D(2026, 11, 10), 3
        dias = [d0 + dt.timedelta(k) for k in range(n)]
        hours = [[0.123456, 0, 0, 0, 0, 0] for _ in range(24 * n)]
        fc = [[1.0, 2.0, "attrs"], [0.5, 1.0, "mediana"], [1.0, 2.0, "estado"]]
        return d0, n, hours, ["2026-11-10"], fc, [1, 0, 1], contas, [], erro, {}, dias

    def test_chaves_forma_e_gaps_com_mediana(self):
        p = pd._montar_payload(*self._args([_conta("2026-11", "2026-10-28", "2026-11-26")]))
        self.assertEqual(set(p), self.CHAVES)
        self.assertEqual(p["d0"], "2026-11-10")
        self.assertEqual(p["n"], 3)
        self.assertEqual(len(p["h"]), 24 * 3)
        self.assertTrue(all(len(l) == 6 for l in p["h"]))
        self.assertEqual(p["h"][0][0], 0.123)                # arredondado a 3 casas
        self.assertEqual(p["gaps"], ["2026-11-10", "2026-11-11"])   # horas + dia "mediana", ordenado
        self.assertEqual(len(p["cost"]), 3)
        self.assertEqual(p["bills_used"], ["2026-11"])
        self.assertEqual(p["borrowed_days"], 0)
        self.assertIsNone(p["aviso_contas"])
        json.dumps(p)                                        # serializavel para o WS

    def test_sem_contas(self):
        p = pd._montar_payload(*self._args([], erro="ausente"))
        self.assertEqual(set(p), self.CHAVES)
        self.assertIsNone(p["cost"])
        self.assertIsNone(p["fixed"])
        self.assertEqual(p["bills_used"], [])
        self.assertIn("ausente", p["aviso_contas"])


if __name__ == "__main__":
    unittest.main()
