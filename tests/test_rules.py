"""Testes das regras do Planner (parte pura: tabela, validacao). Sem homeassistant."""
import asyncio
import os
import re
import unicodedata
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "energy_analytics"))
import rules  # noqa: E402

PADROES = {
    "soc_meta": 95, "soc_minimo": 5, "capacidade": 10, "eficiencia_bateria": 95.7,
    "eficiencia_inversor": 90.2, "potencia_maxima": 5, "inicio_descarga": 18,
    "p10_noite": 75, "folga_noite": 20, "p10_dia": 50, "folga_dia": 0,
    "correcao_geracao_real": True, "fator_fora_ponta": 0.830, "fator_intermediario": 1.155,
    "fator_ponta": 1.713, "fator_credito": 0.702,
}
FAIXAS = {
    "soc_meta": (50, 100), "soc_minimo": (0, 50), "capacidade": (1, 30),
    "eficiencia_bateria": (80, 100), "eficiencia_inversor": (80, 100),
    "potencia_maxima": (1, 10), "inicio_descarga": (17, 23), "p10_noite": (0, 100),
    "folga_noite": (0, 100), "p10_dia": (0, 100), "folga_dia": (0, 100),
    "fator_fora_ponta": (0.3, 2), "fator_intermediario": (0.3, 3), "fator_ponta": (0.3, 4),
    "fator_credito": (0, 2),
}


class TestRules(unittest.TestCase):
    def test_padroes(self):
        self.assertEqual(len(rules.RULES), 16)
        self.assertEqual([r.key for r in rules.RULES], list(PADROES))
        for r in rules.RULES:
            self.assertEqual(r.default, PADROES[r.key], r.key)
            self.assertEqual(r.kind, "switch" if r.key == "correcao_geracao_real" else "number")
            if r.key in FAIXAS:
                self.assertEqual((r.min, r.max), FAIXAS[r.key], r.key)
                self.assertGreater(r.step, 0)

    def test_padroes_validos(self):
        self.assertEqual(rules.validar(dict(PADROES)), [])
        self.assertEqual(rules.validar(rules.defaults()), [])

    def test_validar_faixa(self):
        self.assertTrue(rules.validar({"soc_meta": 101}))
        self.assertTrue(rules.validar({"fator_ponta": 4.1}))
        self.assertTrue(rules.validar({"inicio_descarga": 16}))

    def test_validar_minimo_menor_que_meta(self):
        erros = rules.validar({"soc_minimo": 95, "soc_meta": 95})
        self.assertIn("SOC mínimo precisa ficar abaixo do SOC meta", erros)
        # parcial: usa o padrao da outra
        self.assertIn("SOC mínimo precisa ficar abaixo do SOC meta", rules.validar({"soc_minimo": 50, "soc_meta": 50}))
        self.assertEqual(rules.validar({"soc_minimo": 49, "soc_meta": 95}), [])

    def test_validar_chave_desconhecida(self):
        self.assertTrue(rules.validar({"nao_existe": 1}))

    def test_rotulos_geram_entity_id_do_spec(self):
        for r in rules.RULES:
            nome = unicodedata.normalize("NFKD", "Planner " + rules.ROTULOS[r.key]).encode("ascii", "ignore").decode()
            self.assertEqual(re.sub(r"\W+", "_", nome.lower()), f"planner_{r.key}")

    def test_validar_tipo(self):
        self.assertTrue(rules.validar({"soc_meta": "95"}))
        self.assertTrue(rules.validar({"soc_meta": True}))
        self.assertTrue(rules.validar({"correcao_geracao_real": 1}))


class TestGetRules(unittest.IsolatedAsyncioTestCase):
    async def test_concorrente_mesmo_store_carrega_uma_vez(self):
        chamadas = []

        class Fake:
            def __init__(self, hass):
                self.valores = rules.defaults()
                self.aplicado_em = None
                self._lock = asyncio.Lock()
                self._loaded = False

            async def async_load(self):
                chamadas.append(1)
                await asyncio.sleep(0.01)

            async_ensure_loaded = rules.RulesStore.async_ensure_loaded

        original = rules.RulesStore
        rules.RulesStore = Fake
        try:
            class H:
                data = {}
            a, b, c = await asyncio.gather(*(rules.async_get_rules(H) for _ in range(3)))
        finally:
            rules.RulesStore = original
        self.assertIs(a, b)
        self.assertIs(b, c)
        self.assertEqual(len(chamadas), 1)


if __name__ == "__main__":
    unittest.main()
