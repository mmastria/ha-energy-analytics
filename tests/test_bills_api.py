"""Testes da parte pura de bills_api (decisao de destino, upload em disco, confirmacao).

Sem homeassistant. Fixture 100% sintetica."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "energy_analytics"))
import bills_api as b  # noqa: E402
import edp_reader  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "nf3e_sintetica.xml")


class Decidir(unittest.TestCase):
    def test_gravar(self):
        acao, msg = b.decidir_destino("2026-12", "pdf", "a", None)
        self.assertEqual(acao, "gravar")
        self.assertIn("2026-12", msg)

    def test_mesmo_conteudo_ignora(self):
        self.assertEqual(b.decidir_destino("2026-12", "pdf", "a", "a")[0], "ignorar")

    def test_conteudo_diferente_recusa(self):
        acao, msg = b.decidir_destino("2026-12", "xml", "a", "b")
        self.assertEqual(acao, "recusar")
        self.assertIn("2026-12", msg)
        self.assertIn("já existe", msg)

    def test_sem_referencia(self):
        acao, msg = b.decidir_destino(None, "pdf", "a", None)
        self.assertEqual(acao, "recusar")
        self.assertIn("referência não encontrada", msg)

    def test_extensao_invalida(self):
        self.assertEqual(b.decidir_destino("2026-12", "exe", "a", None)[0], "recusar")

    def test_extensao_maiuscula_ou_com_ponto_nao_passa_despercebida(self):
        self.assertEqual(b.decidir_destino("2026-12", "../x", "a", None)[0], "recusar")

    def test_referencia_malformada_recusa(self):
        # a referencia vira nome de arquivo: nada fora de AAAA-MM
        self.assertEqual(b.decidir_destino("../../etc", "pdf", "a", None)[0], "recusar")


class Formatos(unittest.TestCase):
    def test_xml_passa_a_prevalecer(self):
        acao, msg = b.decidir_destino("2026-12", "xml", "a", None, outro_formato=True)
        self.assertEqual(acao, "gravar")
        self.assertIn("o XML passa a prevalecer sobre o PDF de 2026-12", msg)

    def test_pdf_com_xml_existente(self):
        acao, msg = b.decidir_destino("2026-12", "pdf", "a", None, outro_formato=True)
        self.assertEqual(acao, "gravar")
        self.assertIn("enviado pdf; o xml existente continua prevalecendo", msg.lower())

    def test_sem_outro_formato_sem_aviso(self):
        self.assertNotIn("prevalec", b.decidir_destino("2026-12", "xml", "a", None)[1])


class SemRequestApp(unittest.TestCase):
    def test_view_nao_le_hass_de_request_app(self):
        src = open(b.__file__, encoding="utf-8").read()
        self.assertNotIn('request.app[', src)
        self.assertIn("self._hass", src)


class Upload(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta, True)
        with open(FIX, encoding="utf-8") as f:
            self.xml = f.read()

    def _tmp(self, conteudo: str, nome=".upload-x") -> str:
        p = os.path.join(self.pasta, nome)
        with open(p, "w", encoding="utf-8") as f:
            f.write(conteudo)
        return p

    def _ref(self):
        p = self._tmp(self.xml, ".upload-probe")
        ref = edp_reader.ler_xml(p)["referencia"]
        os.remove(p)
        return ref

    def test_grava_com_nome_da_referencia(self):
        ref = self._ref()
        r = b.processar_upload(self.pasta, self._tmp(self.xml), "xml")
        self.assertEqual((r["acao"], r["referencia"]), ("gravar", ref))
        self.assertTrue(os.path.exists(os.path.join(self.pasta, f"{ref}.xml")))
        self.assertEqual([f for f in os.listdir(self.pasta) if f.startswith(".upload")], [])

    def test_mesmo_conteudo_ignora_e_apaga_temporario(self):
        b.processar_upload(self.pasta, self._tmp(self.xml), "xml")
        r = b.processar_upload(self.pasta, self._tmp(self.xml), "xml")
        self.assertEqual(r["acao"], "ignorar")
        self.assertEqual([f for f in os.listdir(self.pasta) if f.startswith(".upload")], [])

    def test_mes_existente_com_conteudo_diferente_e_recusado_sem_sobrescrever(self):
        ref = self._ref()
        b.processar_upload(self.pasta, self._tmp(self.xml), "xml")
        destino = os.path.join(self.pasta, f"{ref}.xml")
        original = open(destino, encoding="utf-8").read()
        outro = self.xml.replace("</NF3e>", "<!-- alterado --></NF3e>")
        self.assertNotEqual(outro, self.xml)
        r = b.processar_upload(self.pasta, self._tmp(outro), "xml")
        self.assertEqual(r["acao"], "recusar")
        self.assertIn(ref, r["mensagem"])
        self.assertIn("já existe", r["mensagem"])
        self.assertEqual(open(destino, encoding="utf-8").read(), original)
        self.assertEqual([f for f in os.listdir(self.pasta) if f.startswith(".upload")], [])

    def test_corrida_destino_criado_entre_decisao_e_gravacao(self):
        ref = self._ref()
        destino = os.path.join(self.pasta, f"{ref}.xml")
        original = decidir = b.decidir_destino
        chamadas = []

        def com_corrida(*a, **k):
            r = decidir(*a, **k)
            if not chamadas:  # processo externo grava logo apos a 1a decisao
                with open(destino, "w", encoding="utf-8") as f:
                    f.write("externo")
            chamadas.append(r[0])
            return r

        b.decidir_destino = com_corrida
        self.addCleanup(setattr, b, "decidir_destino", original)
        r = b.processar_upload(self.pasta, self._tmp(self.xml), "xml")
        self.assertEqual(chamadas[0], "gravar")
        self.assertEqual(r["acao"], "recusar")
        self.assertIn("já existe", r["mensagem"])
        with open(destino, encoding="utf-8") as f:
            self.assertEqual(f.read(), "externo")
        self.assertEqual([f for f in os.listdir(self.pasta) if f.startswith(".upload")], [])

    def test_arquivo_ilegivel_recusa(self):
        r = b.processar_upload(self.pasta, self._tmp("lixo"), "xml")
        self.assertEqual(r["acao"], "recusar")
        self.assertIsNone(r["referencia"])
        self.assertEqual(os.listdir(self.pasta), [])

    def test_pdf_ilegivel_recusa_sem_levantar(self):
        r = b.processar_upload(self.pasta, self._tmp("%PDF- nao e pdf"), "pdf")
        self.assertEqual(r["acao"], "recusar")
        self.assertEqual(os.listdir(self.pasta), [])


class Confirmar(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta, True)

    def _grava(self, dados):
        with open(os.path.join(self.pasta, "contas.json"), "w", encoding="utf-8") as f:
            json.dump(dados, f)

    def test_confirma(self):
        self._grava({"schema": 1, "contas": [{"referencia": "2026-01", "confirmada": False},
                                             {"referencia": "2026-02", "confirmada": False}]})
        self.assertTrue(b.confirmar(self.pasta, "2026-02"))
        d = json.load(open(os.path.join(self.pasta, "contas.json"), encoding="utf-8"))
        self.assertEqual([c["confirmada"] for c in d["contas"]], [False, True])
        self.assertEqual(d["schema"], 1)
        self.assertFalse(os.path.exists(os.path.join(self.pasta, "contas.json.tmp")))

    def test_referencia_inexistente(self):
        self._grava({"contas": [{"referencia": "2026-01"}]})
        self.assertFalse(b.confirmar(self.pasta, "2025-01"))

    def test_sem_arquivo_ou_corrompido(self):
        self.assertFalse(b.confirmar(self.pasta, "2026-01"))
        with open(os.path.join(self.pasta, "contas.json"), "w") as f:
            f.write("{nao json")
        self.assertFalse(b.confirmar(self.pasta, "2026-01"))
        self.assertEqual(open(os.path.join(self.pasta, "contas.json")).read(), "{nao json")


class CriarSemSobrescrever(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.origem = os.path.join(self.pasta, "origem")
        with open(self.origem, "wb") as f:
            f.write(b"x" * 200000)
        self.destino = os.path.join(self.pasta, "2026-12.xml")

    def test_fallback_remove_parcial_se_a_copia_falha(self):
        # sem hard link (SMB/exFAT) e a escrita falha depois do arquivo criado
        class Falha:
            def __init__(self, fh):
                self.fh = fh

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.fh.close()

            def write(self, b):
                self.fh.write(b[:10])
                raise OSError(28, "disco cheio")

        real_open = open

        def fake_open(path, mode="r", *a, **k):
            fh = real_open(path, mode, *a, **k)
            return Falha(fh) if mode == "xb" else fh

        with mock.patch.object(b.os, "link", side_effect=OSError(1, "sem suporte")), \
                mock.patch("builtins.open", fake_open):
            with self.assertRaises(OSError):
                b._criar_sem_sobrescrever(self.origem, self.destino)
        self.assertFalse(os.path.exists(self.destino))

    def test_fallback_nao_apaga_arquivo_alheio(self):
        with open(self.destino, "wb") as f:
            f.write(b"alheio")
        with mock.patch.object(b.os, "link", side_effect=OSError(1, "sem suporte")):
            with self.assertRaises(FileExistsError):
                b._criar_sem_sobrescrever(self.origem, self.destino)
        with open(self.destino, "rb") as f:
            self.assertEqual(f.read(), b"alheio")


class MensagemErro(unittest.TestCase):
    def test_pasta_inexistente(self):
        m = b.descrever_erro_pasta(FileNotFoundError(2, "No such file"))
        self.assertIn("/media/EDP não existe", m)
        self.assertNotIn("FileNotFoundError", m)

    def test_permissao(self):
        m = b.descrever_erro_pasta(PermissionError(13, "x"))
        self.assertIn("permissão", m)
        self.assertNotIn("PermissionError", m)

    def test_generico_so_classe(self):
        m = b.descrever_erro_pasta(ValueError("segredo do arquivo"))
        self.assertIn("ValueError", m)
        self.assertNotIn("segredo", m)


class Notificacao(unittest.TestCase):
    def test_texto_sem_dados_pessoais(self):
        t = b.texto_notificacao({"contas": [{"referencia": "2026-01"}, {"referencia": "2026-02"}],
                                 "lidas_agora": ["2026-02"],
                                 "falhas": [{"arquivo": "2026-03", "motivo": "ValueError"}]})
        self.assertIn("2026-02", t)
        self.assertIn("2026-03", t)
        self.assertIn("ValueError", t)

    def test_nada_novo(self):
        t = b.texto_notificacao({"contas": [{"referencia": "2026-01"}], "lidas_agora": [], "falhas": []})
        self.assertIn("nenhuma", t.lower())


class PdfDaConta(unittest.TestCase):
    def test_so_referencia_valida_com_pdf_na_pasta(self):
        with tempfile.TemporaryDirectory() as pasta:
            open(os.path.join(pasta, "2016-03.pdf"), "wb").close()
            self.assertEqual(b.caminho_pdf(pasta, "2016-03"), os.path.join(pasta, "2016-03.pdf"))
            for ruim in ("2016-04", "../2016-03", "2016-13", "", None):
                self.assertIsNone(b.caminho_pdf(pasta, ruim), ruim)
            contas = b.marcar_pdfs(pasta, [{"referencia": "2016-03"}, {"referencia": "2016-04"}])
            self.assertEqual([c["pdf"] for c in contas], [True, False])


if __name__ == "__main__":
    unittest.main()
