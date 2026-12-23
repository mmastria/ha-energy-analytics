"""Testes do leitor das contas da EDP. Fixtures 100% sintéticas (nenhum dado real)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "energy_analytics"))
import edp_reader as r  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "nf3e_sintetica.xml")

TEXTO_PDF = """\
NOTA FISCAL N° 000.111.222 - SÉRIE 001            DATA DE EMISSÃO: 27/01/2026
Modalidade Tarifária: Convencional
RUA FICTICIA S/N BAIRRO TESTE                     24/12/2025             26/01/2026               33                     25/02/2026
        JAN/2026                10/02/2026                   644,73
0605  TUSD - Energia Ativa Fornecida                                    kWh        829,0000      0,58665862          486,34           20,22          486,34  18,000           87,54      0,45667000          PIS                690,49    0,90           6,21
0699  TUSD - En. At. Inj. mUC mPT GDII 01/2026                          kWh       281,0000-      0,36209964         101,75-           5,16-            0,00  0,0000            0,00      0,34373551          PIS Energi        200.62-  0,900-          1.81-
0601  TE - Energia Ativa Fornecida                                      kWh        829,0000      0,42395657          351,46           14,61          351,46  18,000           63,26      0,33003000          COFINS             690.49   4,170          28.80
0699  TE - En. At. Inj. mUC mPT GDII 01/2026                            kWh       281,0000-      0,42398577         119,14-           4,95-         119,14-  18,000           21,45-      0,33003000          COFINS Ene        200.62-  4,170-          8.36-
0698  Adicional Bandeira Amarela                                        kWh        175,8485      0,02422540            4,26            0,18            4,26  18,000            0,77      0,01885000
0699  Adicional Bandeira Amarela Energia Inj.                           kWh        59,6061-      0,02415860           1,44-           0,06-           1,44-  18,000           0,26-      0,01885000
0807  Contribuição de Ilum. Pública - Lei Municipal                                                                         25,00                                                              0,00000000
Energia Injetada no mês                    300,0000kWh
Saldo Atualizado no mês 12,50
"""


# Layout anterior à NF3e (dez/2023 a set/2025), com micro/minigeração. Valores sintéticos.
TEXTO_PDF_ANTIGO = """\
 Nota Fiscal/Conta de Energia Elétrica nº 000.000.001 Série Única
 FULANO DE TAL                                   R$ 159,00     0000000000
 GRUPO/SUBGRUPO: B - B1  CLASSE/SUBCLASSE: RESIDENCIAL     400     11/09/2025
 TP FORNECIMENTO: TRIFÁSICO        MODALIDADE TARIFÁRIA: CONVENCIONAL
 RUA FICTICIA S/N                                                  Agosto/2025
 Bandeira Tarifária Vigente na Data de Faturamento: VERMELHA 2          Emissão           28/08/2025
 Nº dias Fat. Bandeira Vermelha : 03 dias (29/07/2025 a 31/07/2025)     Leitura Anterior  28/07/2025
 Nº dias Fat. Bandeira VERMELHA 2 : 27 dias (01/08/2025 a 27/08/2025)   Leitura Atual     27/08/2025
                                                                        Nº Dias de Faturamento   30 Dias
                                                                        PREV. PROXIMA LEITURA 26/09/2025
 Ativo          00000001      1.000      1.400   1,00000     400,00
 Ativo injetado 00000001      2.000      2.350   1,00000     350,00
0605  TUSD - Energia Ativa Fornecida              400,0000   0,40000000   160,00  0,50000000   200,00 18,00  36,00  164,00 1,19  1,95 5,48  8,99  200,00
0699  TUSD - En. At. Inj. mUC mPT GDII 08/2025    300,0000-  0,30000000    90,00- 0,32000000     0,00  0,00   0,00   96,00- 1,19  1,14- 5,48  5,26-  96,00-
0601  TE - Energia Ativa Fornecida                400,0000   0,30000000   120,00  0,40000000   160,00 18,00  28,80  131,20 1,19  1,56 5,48  7,19  160,00
0699  TE - En. At. Inj. mUC mPT GDII 08/2025      300,0000-  0,30000000    90,00- 0,40000000   120,00- 18,00  21,60-  98,40- 1,19  1,17- 5,48  5,39- 120,00-
0698  Adicional Bandeira Vermelha                  40,0000   0,04000000     1,60  0,05000000     2,00 18,00   0,36    1,64 1,19  0,02 5,48  0,09    2,00
0699  Adicional Bandeira Vermelha 2 En Inj         30,0000-  0,07000000     2,10- 0,10000000     3,00- 18,00   0,54-   2,46- 1,19  0,03- 5,48  0,13-   3,00-
      ITENS FINANCEIROS
0999  Bônus Itaipu-Lei 10.438/2002                                                            4,00-
0807  CIP - Contribuição Municipal                                                           20,00
      4,43   159,00  TOTAL  75,33  255,86
 Atendimento EDP 0800 721 0123
 0000000000        11/09/2025        R$ 159,00
Energia Injetada no mês                350,0000kWh
Créditos Recebidos                       0,0000kWh
Saldo Atualizado no mês                 50,0000kWh
    Mês/Ano    Consumo Ativo Valor Total
    08/25       400       159,00
    07/25       500       200,00
"""

# Layout anterior, sem geração (segunda via, rótulos colados).
TEXTO_PDF_ANTIGO_SEM_GD = """\
 Conta do MêsJaneiro/2024
MODALIDADE TARIFÁRIA: CONVENCIONAL TENSÃO NOMINAL: 220 / 127 V
Bandeira Tarifária Vigente na Data de Faturamento: VERDE Emissão 25/01/2024
Nº dias Fat. Bandeira VERDE: 23 dias (30/12/2023 à 21/01/2024) Leitura anterior 29/12/2023
 Leitura atual 21/01/2024
 Previsão Próxima leitura 29/01/2024
 N° dias Fat. 23
0605 TUSD - Consumo       500,0000 0,40000000 200,00 0,50000000 250,00 18,00 45,00 205,00 1,19 2,44 5,50 11,28 250,00
0601 TE - Consumo         500,0000 0,25000000 125,00 0,30000000 150,00 18,00 27,00 123,00 1,19 1,46 5,50  6,77 150,00
 ITENS FINANCEIROS
0807 CIP - Contribuição Municipal 25,00
 0000000000 15/02/2024 R$ 425,00
"""


def _fix() -> str:
    with open(FIX, encoding="utf-8") as f:
        return f.read()


# Layout da Bandeirante (2015 a jun/2017). Valores sintéticos.
TEXTO_PDF_BANDEIRANTE = """\
   Emissão        Apresentação                      000000000
   FULANO DE TAL                25/03/2016     31/03/2016
                                                      11/04/2016
   Março/2016
   Leitura Anterior      24/02/2016
   Leitura Atual      24/03/2016
   Consumo Port. CAT 61: Quant. = 100,00 KWH Preço Médio = 0,70000000 Total R$ = 70,00
   Consumo            100,00 KWH      0,20000000     +     0,30000000           50,00
   Adicional Bandeira Amarela                                                    2,50
   PIS          70,00       1,00%        0,70
   COFINS       70,00       4,00%        2,80
   ICMS         70,00      20,00%       14,00
   CIP - Contribuição Municipal                                                  5,00
   000000000      11/04/2016        R$ 75,00
"""


class LerXml(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _grava(self, nome, txt):
        p = os.path.join(self.tmp, nome)
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
        return p

    def test_xml_totais(self):
        c = r.ler_xml(FIX)
        self.assertEqual(c["referencia"], "2026-11")
        self.assertEqual(c["consumo_kwh"], 476)
        self.assertEqual(c["injetado_kwh"], 334)
        self.assertEqual(c["total"], 242.06)
        self.assertTrue(c["validacao"]["ok"], c["validacao"])
        self.assertEqual(c["periodo"]["dias"], 29)

    def test_xml_sem_dados_pessoais(self):
        c = r.ler_xml(FIX)
        s = json.dumps(c)
        self.assertNotIn("FULANO", s)
        self.assertNotIn("00000000000", s)
        self.assertNotIn("instalacao", c)
        self.assertNotIn("nota_fiscal", c)

    def test_xml_bandeira_injetada(self):
        extra = ('<det nItem="6"><prod><cProd>ZC0381</cProd><xProd>ADICIONAL DE BANDEIRA AMARELA</xProd>'
                 '<uMed>2</uMed><qFaturada>10.0000</qFaturada><vItem>0.02</vItem><vProd>0.20</vProd></prod>'
                 '<imposto></imposto></det>\n<total>')
        p = self._grava("b.xml", _fix().replace("<total>", extra, 1))
        c = r.ler_xml(p)
        it = [i for i in c["itens"] if i["codigo"] == "ZC0381"][0]
        self.assertEqual(it["tipo"], "bandeira_injetada")
        self.assertLess(it["valor"], 0)

    def test_xml_balanco_de_creditos(self):
        # sintético: saldo anterior 50, atual 66, compensado 334 -> injetado no mês 350, nada do saldo
        sal = ('<gSCEE><gSaldoCred><vSaldAnt>50.0000</vSaldAnt><vCredExpirado>0.0000</vCredExpirado>'
               '<vSaldAtual>66.0000</vSaldAtual></gSaldoCred></gSCEE>\n<det nItem="1">')
        c = r.ler_xml(self._grava("c.xml", _fix().replace('<det nItem="1">', sal, 1)))
        self.assertEqual(c["compensado_kwh"], 334)
        self.assertEqual(c["injetado_mes_kwh"], 350)
        self.assertEqual(c["creditos_usados_kwh"], 0)
        self.assertEqual(c["saldo_creditos_kwh"], 66)
        self.assertEqual(c["faturado_kwh"], 142)
        # saldo caiu de 100 para 0 e compensou 334: 234 do mês e 100 do saldo
        sal2 = sal.replace("50.0000", "100.0000").replace("66.0000", "0.0000")
        c = r.ler_xml(self._grava("d.xml", _fix().replace('<det nItem="1">', sal2, 1)))
        self.assertEqual(c["injetado_mes_kwh"], 234)
        self.assertEqual(c["creditos_usados_kwh"], 100)

    def test_xml_sem_saldo(self):
        c = r.ler_xml(FIX)
        self.assertIsNone(c["injetado_mes_kwh"])
        self.assertIsNone(c["creditos_usados_kwh"])
        self.assertEqual(c["faturado_kwh"], 142)

    def test_xml_vazio(self):
        p = self._grava("v.xml", '<nf3eProc xmlns="http://www.portalfiscal.inf.br/nf3e"/>')
        self.assertLess(os.path.getsize(p), 500)
        self.assertIsNone(r.ler_xml(p))

    def test_soma_diferente(self):
        p = self._grava("s.xml", _fix().replace("<vNF>242.06</vNF>", "<vNF>243.06</vNF>"))
        c = r.ler_xml(p)
        self.assertIs(c["validacao"]["ok"], False)
        self.assertTrue(any("soma dos itens" in o for o in c["validacao"]["observacoes"]))


class LerTexto(unittest.TestCase):
    def test_texto_pdf(self):
        c = r.ler_texto_pdf(TEXTO_PDF)
        self.assertIsNotNone(c)
        self.assertEqual(c["referencia"], "2026-01")
        self.assertEqual(c["total"], 644.73)
        self.assertEqual(c["consumo_kwh"], 829)
        self.assertEqual(c["injetado_kwh"], 281)
        self.assertTrue(c["validacao"]["ok"], c["validacao"])
        self.assertNotIn("instalacao", c)
        self.assertNotIn("nota_fiscal", c)

    def test_texto_pdf_balanco(self):
        c = r.ler_texto_pdf(TEXTO_PDF)
        self.assertEqual(c["injetado_mes_kwh"], 300)
        self.assertEqual(c["compensado_kwh"], 281)
        self.assertEqual(c["creditos_usados_kwh"], 0)
        self.assertEqual(c["faturado_kwh"], 548)
        self.assertEqual(c["saldo_creditos_kwh"], 12.5)

    def test_texto_pdf_antigo(self):
        c = r.ler_texto_pdf(TEXTO_PDF_ANTIGO)
        self.assertIsNotNone(c)
        self.assertEqual(c["referencia"], "2025-08")
        self.assertEqual(c["total"], 159.0)
        self.assertEqual(c["vencimento"], "2025-09-11")
        self.assertEqual(c["emissao"], "2025-08-28")
        self.assertEqual(c["periodo"], {"inicio": "2025-07-28", "fim": "2025-08-27", "dias": 30})
        self.assertEqual(c["proxima_leitura"], "2025-09-26")
        self.assertEqual(c["modalidade"], "convencional")
        self.assertEqual(len(c["itens"]), 8)
        self.assertEqual(c["consumo_kwh"], 400)
        self.assertEqual(c["injetado_kwh"], 300)
        self.assertEqual(c["injetado_mes_kwh"], 350)
        self.assertEqual(c["saldo_creditos_kwh"], 50)
        self.assertEqual(c["creditos_usados_kwh"], 0)
        self.assertEqual(c["faturado_kwh"], 100)
        self.assertEqual(c["valores"]["cip"], 20.0)
        self.assertEqual(c["valores"]["deducoes"], -4.0)
        self.assertEqual(c["valores"]["bandeira_injetada"], -3.0)
        self.assertEqual(c["tarifas"]["tusd_com_tributos"], 0.5)
        self.assertEqual(c["tarifas"]["te_aneel"], 0.3)
        self.assertTrue(c["validacao"]["ok"], c["validacao"])
        self.assertNotIn("FULANO", json.dumps(c))

    def test_texto_pdf_antigo_sem_geracao(self):
        c = r.ler_texto_pdf(TEXTO_PDF_ANTIGO_SEM_GD)
        self.assertEqual(c["referencia"], "2024-01")
        self.assertEqual(c["total"], 425.0)
        self.assertEqual(c["periodo"], {"inicio": "2023-12-29", "fim": "2024-01-21", "dias": 23})
        self.assertEqual(c["proxima_leitura"], "2024-01-29")
        self.assertEqual(c["consumo_kwh"], 500)
        self.assertEqual(c["injetado_kwh"], 0)
        self.assertIsNone(c["injetado_mes_kwh"])
        self.assertIsNone(c["saldo_creditos_kwh"])
        self.assertEqual(c["valores"]["cip"], 25.0)
        self.assertTrue(c["validacao"]["ok"], c["validacao"])

    def test_texto_sem_conta(self):
        self.assertIsNone(r.ler_texto_pdf("nada a ver"))


class Montar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _xml(self, ref, ini, fim, extra=""):
        t = (_fix().replace("202611", ref.replace("-", ""))
             .replace("2026-11-26", "@FIM@").replace("2026-10-28", ini).replace("@FIM@", fim) + extra)
        with open(os.path.join(self.tmp, ref + ".xml"), "w", encoding="utf-8") as f:
            f.write(t)

    def test_reaproveitada_perde_identificadores_antigos(self):
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        d1 = r.montar(self.tmp, None)
        d1["contas"][0].update(instalacao="X", nota_fiscal="Y")
        d2 = r.montar(self.tmp, d1)
        self.assertNotIn("instalacao", d2["contas"][0])
        self.assertNotIn("nota_fiscal", d2["contas"][0])

    def test_montar_reaproveita(self):
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        d1 = r.montar(self.tmp, None)
        self.assertEqual(d1["lidas_agora"], ["2026-11"])
        d1["contas"][0]["confirmada"] = True
        d2 = r.montar(self.tmp, d1)
        self.assertEqual(d2["lidas_agora"], [])
        self.assertTrue(d2["contas"][0]["confirmada"])

    def test_schema_antigo_reler_mantem_confirmada(self):
        # índice de um schema anterior: relê para ganhar os campos novos, sem perder a conferência
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        d1 = r.montar(self.tmp, None)
        d1["schema"] = 1
        d1["contas"][0]["confirmada"] = True
        del d1["contas"][0]["faturado_kwh"]
        d2 = r.montar(self.tmp, d1)
        self.assertEqual(d2["lidas_agora"], [])
        self.assertTrue(d2["contas"][0]["confirmada"])
        self.assertEqual(d2["contas"][0]["faturado_kwh"], 142)

    def test_confirmada_default_false(self):
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        self.assertIs(r.montar(self.tmp, None)["contas"][0]["confirmada"], False)

    def test_confirmada_nao_herdada_se_arquivo_muda(self):
        # arquivo trocado na mao: a conferencia do usuario era sobre OUTRO conteudo
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        d1 = r.montar(self.tmp, None)
        d1["contas"][0]["confirmada"] = True
        self._xml("2026-11", "2026-10-28", "2026-11-26", extra="<!-- x -->")
        d2 = r.montar(self.tmp, d1)
        self.assertEqual(d2["lidas_agora"], ["2026-11"])
        self.assertIs(d2["contas"][0]["confirmada"], False)

    def test_arquivo_ilegivel_nao_aborta_a_varredura(self):
        self._xml("2026-10", "2026-09-28", "2026-10-28")
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        ruim = os.path.join(self.tmp, "2026-11.xml")
        orig = r._sha

        def sha(path):
            if path == ruim:
                raise PermissionError(13, "negado", path)
            return orig(path)

        with mock.patch.object(r, "_sha", sha):
            d = r.montar(self.tmp, None)
        self.assertEqual([c["referencia"] for c in d["contas"]], ["2026-10"])
        self.assertEqual(d["falhas"], [{"arquivo": "2026-11", "motivo": "PermissionError"}])

    def test_continuidade(self):
        self._xml("2026-10", "2026-09-28", "2026-10-28")
        self._xml("2026-11", "2026-11-02", "2026-11-26")  # buraco de 5 dias
        d = r.montar(self.tmp, None)
        a, b = d["contas"]
        self.assertTrue(a["validacao"]["ok"])
        self.assertIs(b["validacao"]["ok"], False)

    def test_continuidade_some_ao_preencher_lacuna(self):
        self._xml("2026-10", "2026-09-28", "2026-10-28")
        self._xml("2026-12", "2026-11-26", "2026-12-26")  # falta novembro
        d1 = r.montar(self.tmp, None)
        self.assertIs(d1["contas"][1]["validacao"]["ok"], False)
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        d2 = r.montar(self.tmp, d1)
        self.assertEqual(d2["lidas_agora"], ["2026-11"])
        self.assertEqual([c["referencia"] for c in d2["contas"]], ["2026-10", "2026-11", "2026-12"])
        self.assertTrue(all(c["validacao"]["ok"] for c in d2["contas"]), d2["contas"][2]["validacao"])

    def test_arquivos_ruins_nao_abortam(self):
        self._xml("2026-10", "2026-09-28", "2026-10-28")
        sem_vnf = _fix().replace("<vNF>242.06</vNF>", "").replace("202611", "202609")
        with open(os.path.join(self.tmp, "2026-09.xml"), "w", encoding="utf-8") as f:
            f.write(sem_vnf)
        with open(os.path.join(self.tmp, "2026-08.pdf"), "wb") as f:
            f.write(b"lixo" * 200)
        d = r.gravar(self.tmp)
        self.assertEqual([c["referencia"] for c in d["contas"]], ["2026-10"])
        self.assertEqual(sorted(x["arquivo"] for x in d["falhas"]), ["2026-08", "2026-09"])
        self.assertTrue(all(set(x) == {"arquivo", "motivo"} for x in d["falhas"]))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "contas.json")))

    def test_referencia_do_arquivo(self):
        self.assertEqual(r.referencia_do_arquivo("/x/2026-03.pdf"), "2026-03")
        self.assertEqual(r.referencia_do_arquivo("2026-12.xml"), "2026-12")
        self.assertIsNone(r.referencia_do_arquivo("/x/contas.json"))
        self.assertIsNone(r.referencia_do_arquivo("/x/2026-13.pdf"))

    def test_gravar(self):
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        d = r.gravar(self.tmp)
        self.assertEqual(d["lidas_agora"], ["2026-11"])
        with open(os.path.join(self.tmp, "contas.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["contas"][0]["referencia"], "2026-11")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "contas.json.tmp")))
        self.assertEqual(r.gravar(self.tmp)["lidas_agora"], [])

    def test_gravar_json_corrompido(self):
        self._xml("2026-11", "2026-10-28", "2026-11-26")
        with open(os.path.join(self.tmp, "contas.json"), "w") as f:
            f.write("{quebrado")
        self.assertEqual(r.gravar(self.tmp)["lidas_agora"], ["2026-11"])


class LayoutBandeiranteEColado(unittest.TestCase):
    def test_bandeirante_rateia_tributos_e_fecha_no_total(self):
        c = r.ler_texto_pdf(TEXTO_PDF_BANDEIRANTE)
        self.assertEqual(c["referencia"], "2016-03")
        self.assertEqual(c["total"], 75.0)
        self.assertEqual(c["consumo_kwh"], 100.0)
        self.assertEqual(c["periodo"], {"inicio": "2016-02-24", "fim": "2016-03-24", "dias": 29})
        self.assertEqual(c["emissao"], "2016-03-25")
        self.assertEqual([i["tipo"] for i in c["itens"]], ["consumo", "consumo", "bandeira", "cip"])
        self.assertEqual(round(sum(i["valor"] for i in c["itens"]), 2), 75.0)
        self.assertEqual(c["impostos"]["icms"], 14.0)
        self.assertTrue(c["validacao"]["ok"], c["validacao"])

    def test_bandeirante_usa_kwh_vezes_tarifa_se_o_total_da_linha_nao_bate(self):
        c = r.ler_texto_pdf(TEXTO_PDF_BANDEIRANTE.replace("0,30000000           50,00", "0,30000000           33,00"))
        self.assertTrue(c["validacao"]["ok"], c["validacao"])
        self.assertEqual(len(c["itens"]), 4)

    def test_codigo_colado_a_descricao(self):
        c = r.ler_texto_pdf(TEXTO_PDF_ANTIGO.replace("0605  TUSD", "0605TUSD").replace("0601  TE", "0601TE"))
        self.assertEqual(c["consumo_kwh"], 400.0)


if __name__ == "__main__":
    unittest.main()
