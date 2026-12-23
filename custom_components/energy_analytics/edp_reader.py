"""Leitor das contas da EDP: XML da NF3e (exato) ou texto do PDF (regras fixas do layout EDP).

Só biblioteca padrão + pypdf (importado só ao ler PDF). Chamado do executor geral: faz I/O de
arquivo, nunca no event loop. Gera um registro por conta, sem dados pessoais (nome, CPF,
endereço, telefone, e-mail, GPS, código de barras e débito automático ficam de fora).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET

NS = "{http://www.portalfiscal.inf.br/nf3e}"
MESES = {m: i + 1 for i, m in enumerate("JAN FEV MAR ABR MAI JUN JUL AGO SET OUT NOV DEZ".split())}
SCHEMA = 2  # 2: campos do balanço de créditos (injetado no mês, créditos usados, faturado)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _tipo(desc: str) -> tuple[str, str | None]:
    d = desc.upper()
    comp = "TUSD" if "TUSD" in d else ("TE" if re.search(r"\bTE\b", d) else None)
    if "ILUM" in d or re.match(r"CIP\b", d):
        return "cip", None
    if any(k in d for k in ("DEDU", "COMPENS", "INTERRUP", "DURAÇÃO", "DURACAO", "BÔNUS", "BONUS")):
        return "deducao", None
    if "JUROS" in d or "MULTA" in d or "ATUALIZA" in d:
        return "encargo", None
    inj = "INJ" in d
    if "BANDEIRA" in d:
        return ("bandeira_injetada" if inj else "bandeira"), None
    if inj:
        return "injecao", comp
    if "ENERGIA" in d or "CONSUMO" in d or "FORNECIDA" in d:
        return "consumo", comp
    return "outro", comp


CREDITO = {"injecao", "bandeira_injetada", "deducao"}


def _balanco(c: dict) -> dict:
    """Balanço do kWh no sistema de compensação (SCEE).

    consumo_kwh = energia fornecida pela rede (o medidor). injetado_kwh / compensado_kwh = energia
    COMPENSADA na conta (as linhas "Inj."), venha da injeção do mês ou do saldo antigo.
    injetado_mes_kwh = o que o medidor registrou como injetado no mês: no PDF vem impresso; no XML
    sai do saldo (atual = anterior + injetado no mês - compensado - expirado), que a NF3e arredonda.
    creditos_usados_kwh = a parte do compensado que veio do saldo de meses anteriores.
    faturado_kwh = fornecido - compensado (o kWh que ficou para pagar).
    """
    comp = c["injetado_kwh"]
    c["compensado_kwh"] = comp
    c["faturado_kwh"] = round(max(c["consumo_kwh"] - comp, 0.0), 4)
    inj = c.get("injetado_mes_kwh")
    if inj is None and c.get("saldo_anterior_kwh") is not None and c.get("saldo_creditos_kwh") is not None:
        inj = round(max(c["saldo_creditos_kwh"] - c["saldo_anterior_kwh"] + comp
                        + (c.get("creditos_expirados_kwh") or 0), 0.0), 4)
    c["injetado_mes_kwh"] = inj
    c["creditos_usados_kwh"] = round(max(comp - inj, 0.0), 4) if inj is not None else None
    return c


def _resumo(c: dict) -> dict:
    it = c["itens"]
    def soma(tipo, comp=None, campo="valor"):
        return round(sum(i[campo] or 0 for i in it if i["tipo"] == tipo and (comp is None or i["componente"] == comp)), 4)
    cons = [i for i in it if i["tipo"] == "consumo" and i["componente"] == "TUSD"] or [i for i in it if i["tipo"] == "consumo"]
    inj = [i for i in it if i["tipo"] == "injecao" and i["componente"] == "TUSD"] or [i for i in it if i["tipo"] == "injecao"]
    def tar(tipo, comp, campo):
        v = [i[campo] for i in it if i["tipo"] == tipo and i["componente"] == comp and i[campo]]
        return v[0] if v else None
    c["consumo_kwh"] = round(sum(i["kwh"] or 0 for i in cons), 4)
    c["injetado_kwh"] = round(abs(sum(i["kwh"] or 0 for i in inj)), 4)
    c["tarifas"] = {
        "te_aneel": tar("consumo", "TE", "tarifa_aneel"),
        "tusd_aneel": tar("consumo", "TUSD", "tarifa_aneel"),
        "te_com_tributos": tar("consumo", "TE", "tarifa_com_tributos"),
        "tusd_com_tributos": tar("consumo", "TUSD", "tarifa_com_tributos"),
        "credito_te_com_tributos": tar("injecao", "TE", "tarifa_com_tributos"),
        "credito_tusd_com_tributos": tar("injecao", "TUSD", "tarifa_com_tributos"),
    }
    _balanco(c)
    c["valores"] = {
        "consumo": soma("consumo"),
        "injecao": soma("injecao"),
        "bandeira": soma("bandeira"),
        "bandeira_injetada": soma("bandeira_injetada"),
        "cip": soma("cip"),
        "deducoes": soma("deducao"),
        "encargos": soma("encargo"),
        "outros": soma("outro"),
    }
    return c


def _validar(c: dict) -> dict:
    obs = []
    s = round(sum(i["valor"] for i in c["itens"]), 2)
    if abs(s - c["total"]) > 0.05:
        obs.append(f"soma dos itens {s:.2f} difere do total {c['total']:.2f}")
    for i in c["itens"]:
        if i["kwh"] and i["tarifa_com_tributos"]:
            calc = abs(i["kwh"]) * i["tarifa_com_tributos"]
            if abs(calc - abs(i["valor"])) > 0.05:
                obs.append(f"{i['descricao']}: kWh x tarifa = {calc:.2f}, valor {abs(i['valor']):.2f}")
    if not c["consumo_kwh"]:
        obs.append("consumo em kWh não encontrado")
    if not c.get("periodo", {}).get("inicio"):
        obs.append("período de leitura não encontrado")
    c["validacao"] = {"ok": not obs, "observacoes": obs}
    return c


def ler_xml(path: str) -> dict | None:
    if os.path.getsize(path) < 500:
        return None
    try:
        raiz = ET.parse(path).getroot()
    except ET.ParseError:
        return None
    inf = raiz.find(f".//{NS}infNF3e")
    if inf is None:
        return None
    g = lambda e, t: (e.find(f".//{NS}{t}").text if e is not None and e.find(f".//{NS}{t}") is not None else None)
    ide, fat, tot, ac, med = (inf.find(f"{NS}{x}") for x in ("ide", "gFat", "total", "acessante", "gMed"))
    comp = g(fat, "CompetFat")
    itens = []
    for det in inf.iter(f"{NS}det"):
        p = det.find(f".//{NS}prod")
        desc = g(p, "xProd") or ""
        cod = g(p, "cProd") or ""
        tipo, cmp_ = _tipo(desc)
        if re.fullmatch(r"ZC\d\d8\d", cod):  # ZC0381, ZC5184...: parcela da energia injetada
            tipo = {"bandeira": "bandeira_injetada", "consumo": "injecao"}.get(tipo, tipo)
        v = float(g(p, "vProd") or 0)
        q = g(p, "qFaturada")
        u = g(p, "uMed")
        kwh = float(q) if q and u == "2" else None
        sinal = -1 if tipo in CREDITO else 1
        itens.append({
            "codigo": g(p, "cProd"), "descricao": desc, "tipo": tipo, "componente": cmp_,
            "kwh": (sinal * kwh) if kwh is not None else None,
            "tarifa_com_tributos": float(g(p, "vItem")) if g(p, "vItem") and kwh is not None else None,
            "tarifa_aneel": float(g(det, "vTarifHom")) if g(det, "vTarifHom") else None,
            "valor": round(sinal * v, 2),
            "icms": float(g(det, "vICMS")) if g(det, "vICMS") else 0.0,
        })
    ini, fim = g(med, "dMedAnt"), g(med, "dMedAtu")
    saldo = inf.find(f".//{NS}gSaldoCred")
    c = {
        "referencia": f"{comp[:4]}-{comp[4:]}",
        "fonte": "xml",
        "emissao": (g(ide, "dhEmi") or "")[:10] or None,
        "vencimento": g(fat, "dVencFat"),
        "proxima_leitura": g(fat, "dProxLeitura"),
        "modalidade": {"01": "convencional", "02": "branca"}.get(g(ac, "tpModTar"), g(ac, "tpModTar")),
        "periodo": {"inicio": ini, "fim": fim,
                    "dias": (dt.date.fromisoformat(fim) - dt.date.fromisoformat(ini)).days if ini and fim else None},
        "potencia_geracao_kw": float(g(inf, "vPotInst")) if g(inf, "vPotInst") else None,
        "saldo_creditos_kwh": float(g(saldo, "vSaldAtual")) if g(saldo, "vSaldAtual") else None,
        "saldo_anterior_kwh": float(g(saldo, "vSaldAnt")) if g(saldo, "vSaldAnt") else None,
        "creditos_expirados_kwh": float(g(saldo, "vCredExpirado")) if g(saldo, "vCredExpirado") else None,
        "itens": itens,
        "impostos": {"icms": float(g(tot, "vICMS") or 0), "pis": float(g(tot, "vPISEfet") or 0),
                     "cofins": float(g(tot, "vCOFINSEfet") or 0), "ibs": float(g(tot, "vIBS") or 0),
                     "cbs": float(g(tot, "vCBS") or 0)},
        "total": float(g(tot, "vNF")),
        "confirmada": False,
    }
    return _validar(_resumo(c))


_NUM = r"[\d.]+,\d+-?"


def _n(s: str) -> float:
    neg = s.endswith("-")
    v = float(s.rstrip("-").replace(".", "").replace(",", "."))
    return -v if neg else v


def ler_pdf(path: str) -> dict | None:
    from pypdf import PdfReader
    txt = "\n".join(p.extract_text(extraction_mode="layout") for p in PdfReader(path).pages)
    return ler_texto_pdf(txt)


def _creditos_pdf(c: dict, txt: str) -> None:
    sal = re.search(r"Saldo Atualizado no m[êe]s\s+(" + _NUM + ")", txt)
    c["saldo_creditos_kwh"] = _n(sal.group(1)) if sal else None
    inj = re.search(r"Energia Injetada no m[êe]s\s+(" + _NUM + ")", txt)
    c["injetado_mes_kwh"] = abs(_n(inj.group(1))) if inj else None


MESES_EXTENSO = {m: i + 1 for i, m in enumerate(
    "JANEIRO FEVEREIRO MARÇO ABRIL MAIO JUNHO JULHO AGOSTO SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO".split())}
_ITEM_ANTIGO = re.compile(r"^\s*(\d{4})\s*([A-Za-zÀ-ÿ].*?)((?:\s+" + _NUM + r")+)\s*$")


def ler_texto_pdf_antigo(txt: str) -> dict | None:
    """Layout anterior à NF3e (dez/2023 a set/2025): mês por extenso ("Agosto/2025"), período em
    rótulos ("Leitura Anterior dd/mm/aaaa") e itens sem a coluna da unidade. Linha de energia:
    qtd, tarifa aplicada, valor, tarifa c/ impostos, valor c/ impostos, alíq. ICMS, ICMS, ..., total.
    Linha financeira (CIP, bônus, juros, multa): só o valor."""
    d = lambda s: dt.datetime.strptime(s, "%d/%m/%Y").date().isoformat()
    m = re.search(r"(Janeiro|Fevereiro|Março|Abril|Maio|Junho|Julho|Agosto|Setembro|Outubro|Novembro|Dezembro)/(\d{4})", txt)
    tot = re.search(r"(\d\d/\d\d/\d{4})\s+R\$\s*(" + _NUM + ")", txt)  # rodapé: vencimento e total a pagar
    if not m or not tot:
        return None
    c = {"fonte": "pdf", "itens": [], "confirmada": False,
         "referencia": f"{m.group(2)}-{MESES_EXTENSO[m.group(1).upper()]:02d}",
         "vencimento": d(tot.group(1)), "total": _n(tot.group(2))}
    rot = lambda r: re.search(r + r"\s+(\d\d/\d\d/\d{4})", txt, re.I)
    ini, fim = rot(r"Leitura Anterior"), rot(r"Leitura Atual")
    dias = re.search(r"N[º°o]\s*dias\s+(?:de\s+)?Fat(?:uramento|\.)\s+(\d+)", txt, re.I)
    c["periodo"] = {"inicio": d(ini.group(1)), "fim": d(fim.group(1)),
                    "dias": int(dias.group(1)) if dias else None} if ini and fim else {}
    prox = rot(r"Pr(?:ox|óx)ima Leitura")
    c["proxima_leitura"] = d(prox.group(1)) if prox else None
    em = rot(r"Emiss[ãa]o")
    c["emissao"] = d(em.group(1)) if em else None
    mod = re.search(r"Modalidade Tarif[áa]ria:\s*(\w+)", txt, re.I)
    c["modalidade"] = mod.group(1).lower() if mod else None
    for ln in txt.splitlines():
        mm = _ITEM_ANTIGO.match(ln)
        if not mm:
            continue
        cod, desc = mm.group(1), re.sub(r"\s+", " ", mm.group(2)).strip()
        nums = [_n(x) for x in mm.group(3).split()]
        tipo, comp = _tipo(desc)
        if len(nums) >= 8:
            kwh, aneel, tarifa, icms, valor = nums[0], nums[1], nums[3], abs(nums[6]), nums[-1]
        elif len(nums) == 1:
            kwh, aneel, tarifa, icms, valor = None, None, None, 0.0, nums[0]
        else:
            continue
        c["itens"].append({"codigo": cod, "descricao": desc, "tipo": tipo, "componente": comp,
                           "kwh": kwh, "tarifa_com_tributos": tarifa, "tarifa_aneel": aneel,
                           "valor": round(valor, 2), "icms": icms})  # sinal impresso no PDF
    if not c["itens"]:
        return None
    c["impostos"] = {"icms": round(sum(i["icms"] * (1 if i["valor"] >= 0 else -1) for i in c["itens"]), 2)}
    _creditos_pdf(c, txt)
    return _validar(_resumo(c))


def ler_texto_pdf_bandeirante(txt: str) -> dict | None:
    """Layout da Bandeirante (2015 a jun/2017): uma linha "Consumo <kWh> KWH <TUSD> + <TE> <valor>"
    com tarifas e valores SEM tributos, adicionais de bandeira também sem tributos, e o total da
    energia COM tributos em "Total R$ =" (ou, nas primeiras, na linha "Consumo <kWh> KWH <preço
    médio> <total>"). Os tributos são rateados entre os itens na proporção do valor. CIP e devolução
    de CIP já vêm com o valor final."""
    d = lambda s: dt.datetime.strptime(s, "%d/%m/%Y").date().isoformat()
    m = re.search(r"(Janeiro|Fevereiro|Março|Abril|Maio|Junho|Julho|Agosto|Setembro|Outubro|Novembro|Dezembro)/(\d{4})", txt)
    tot = re.search(r"(\d\d/\d\d/\d{4})\s+R\$\s*(" + _NUM + ")", txt)
    cons = re.search(r"Consumo(?:\s+BVM)?\s+(" + _NUM + r")\s+KWH\s+(" + _NUM + r")\s+\+\s+(" + _NUM + r")\s+(" + _NUM + ")", txt)
    ene = (re.search(r"Total R\$ =\s*(" + _NUM + ")", txt)
           or re.search(r"Consumo\s+" + _NUM + r"\s+KWH\s+" + _NUM + r"\s+(" + _NUM + r")(?![\d,]|\s+\+)", txt))
    if not (m and tot and cons and ene):
        return None
    c = {"fonte": "pdf", "itens": [], "confirmada": False,
         "referencia": f"{m.group(2)}-{MESES_EXTENSO[m.group(1).upper()]:02d}",
         "vencimento": d(tot.group(1)), "total": _n(tot.group(2)),
         "proxima_leitura": None, "modalidade": None}
    rot = lambda r: re.search(r + r"\s+(\d\d/\d\d/\d{4})", txt)
    ini, fim = rot("Leitura Anterior"), rot("Leitura Atual")
    c["periodo"] = {}
    if ini and fim:
        i, f = d(ini.group(1)), d(fim.group(1))
        c["periodo"] = {"inicio": i, "fim": f, "dias": (dt.date.fromisoformat(f) - dt.date.fromisoformat(i)).days}
    em = re.search(r"Emiss[ãa]o[^\n]*\n[^\n]*?(\d\d/\d\d/\d{4})", txt)
    c["emissao"] = d(em.group(1)) if em else None

    kwh, tusd, te = _n(cons.group(1)), _n(cons.group(2)), _n(cons.group(3))
    base = re.search(r"ICMS\s+(" + _NUM + r")\s+" + _NUM + "%", txt)  # base dos tributos = energia com tributos
    energia = _n(base.group(1) if base else ene.group(1))
    icms = re.search(r"ICMS\s+" + _NUM + r"\s+" + _NUM + r"%\s+(" + _NUM + ")", txt)
    icms = _n(icms.group(1)) if icms else 0.0
    impostos = icms
    for nome in ("PIS", "COFINS"):
        t = re.search(nome + r"\s+" + _NUM + r"\s+" + _NUM + r"%\s+(" + _NUM + ")", txt)
        impostos += _n(t.group(1)) if t else 0.0
    bandeiras = [(n, _n(v)) for n, v in re.findall(r"(Adicional Bandeira \w+)\s+(" + _NUM + ")", txt)]
    # kWh x tarifas, e não o total impresso na linha: em algumas faturas de 2015 ele não bate
    sem_tributos = round(kwh * (tusd + te), 2) + sum(v for _, v in bandeiras)
    sobra = round(energia - impostos - sem_tributos, 2)  # parte que a fatura não discrimina
    fator = energia / (energia - impostos)

    def item(cod, desc, valor, qtd=None, aneel=None, icms_i=0.0):
        tipo, comp = _tipo(desc)
        return {"codigo": cod, "descricao": desc, "tipo": tipo, "componente": comp, "kwh": qtd,
                "tarifa_com_tributos": round(aneel * fator, 8) if aneel else None,
                "tarifa_aneel": aneel, "valor": valor, "icms": icms_i}

    energias = [item(None, "TUSD - Consumo", round(kwh * tusd * fator, 2), kwh, tusd),
                item(None, "TE - Consumo", round(kwh * te * fator, 2), kwh, te)]
    energias += [item(None, n, round(v * fator, 2)) for n, v in bandeiras]
    if abs(sobra) > 0.05:
        energias.append(item(None, "Valores não discriminados na fatura", round(sobra * fator, 2)))
    energias[-1]["valor"] = round(energias[-1]["valor"] + energia - sum(i["valor"] for i in energias), 2)
    for i in energias:
        i["icms"] = round(icms * i["valor"] / energia, 2)
    c["itens"] = energias
    for n, v in re.findall(r"(CIP[- ][^\n]*?|Devolução de CIP)\s{2,}(\d[\d.]*,\d\d-?)(?!\d)", txt):
        desc = re.sub(r"\s+", " ", n).strip()
        c["itens"].append(item(None, desc, _n(v)))
        c["itens"][-1]["tipo"], c["itens"][-1]["componente"] = "cip", None
    c["impostos"] = {"icms": icms}
    _creditos_pdf(c, txt)
    c = _validar(_resumo(c))
    if abs(sobra) > 0.05:
        c["validacao"]["observacoes"].append(f"a fatura não discrimina R$ {round(sobra * fator, 2):.2f} do valor da energia")
        c["validacao"]["ok"] = False
    return c


def ler_texto_pdf(txt: str) -> dict | None:
    lines = txt.splitlines()
    c = {"fonte": "pdf", "itens": [], "confirmada": False}
    m = re.search(r"\b(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)/(\d{4})\s+(\d\d/\d\d/\d{4})\s+(" + _NUM + ")", txt)
    if not m:
        return ler_texto_pdf_antigo(txt) or ler_texto_pdf_bandeirante(txt)
    c["referencia"] = f"{m.group(2)}-{MESES[m.group(1)]:02d}"
    d = lambda s: dt.datetime.strptime(s, "%d/%m/%Y").date().isoformat()
    c["vencimento"] = d(m.group(3))
    c["total"] = _n(m.group(4))
    p = re.search(r"(\d\d/\d\d/\d{4})\s+(\d\d/\d\d/\d{4})\s+(\d+)\s+(\d\d/\d\d/\d{4})", txt)
    c["periodo"] = {"inicio": d(p.group(1)), "fim": d(p.group(2)), "dias": int(p.group(3))} if p else {}
    c["proxima_leitura"] = d(p.group(4)) if p else None
    em = re.search(r"DATA DE EMISS[ÃA]O:\s*(\d\d/\d\d/\d{4})", txt)
    c["emissao"] = d(em.group(1)) if em else None
    mod = re.search(r"Modalidade Tarif[áa]ria:\s*(\w+)", txt)
    c["modalidade"] = mod.group(1).lower() if mod else None
    item = re.compile(r"^\s*(\d{4})\s+(.+?)\s{2,}(?:kWh\s+(" + _NUM + r")\s+(" + _NUM + r")\s+)?(" + _NUM + r")(?:\s+(" + _NUM + r"))?(?:\s+(" + _NUM + r"))?(?:\s+(" + _NUM + r"))?(?:\s+(" + _NUM + r"))?(?:\s+(" + _NUM + r"))?")
    for ln in lines:
        mm = item.match(ln)
        if not mm:
            continue
        cod, desc = mm.group(1), mm.group(2).strip()
        tipo, comp = _tipo(desc)
        if mm.group(3):  # linha de energia: qtd, tarifa, valor, pis/cofins, base, aliq, icms, tarifa aneel
            nums = [mm.group(k) for k in range(5, 11) if mm.group(k)]
            kwh, tarifa, valor = _n(mm.group(3)), _n(mm.group(4)), _n(nums[0])
            icms = abs(_n(nums[4])) if len(nums) > 4 else 0.0
            aneel = _n(nums[5]) if len(nums) > 5 else None
        else:
            kwh, tarifa, valor, icms, aneel = None, None, _n(mm.group(5)), 0.0, None
        c["itens"].append({"codigo": cod, "descricao": desc, "tipo": tipo, "componente": comp,
                           "kwh": kwh, "tarifa_com_tributos": tarifa, "tarifa_aneel": aneel,
                           "valor": round(valor, 2), "icms": icms})  # no PDF o sinal vem impresso
    if not c["itens"]:
        return None
    c["impostos"] = {"icms": round(sum(i["icms"] * (1 if i["valor"] >= 0 else -1) for i in c["itens"]), 2)}
    _creditos_pdf(c, txt)
    return _validar(_resumo(c))


def ler_conta(base: str) -> dict | None:
    """base = caminho sem extensão (ex.: /media/EDP/2026-01). XML primeiro, depois PDF."""
    arquivos = {}
    c = None
    if os.path.exists(base + ".xml"):
        arquivos["xml"] = {"nome": os.path.basename(base) + ".xml", "sha256": _sha(base + ".xml")}
        c = ler_xml(base + ".xml")
    if os.path.exists(base + ".pdf"):
        arquivos["pdf"] = {"nome": os.path.basename(base) + ".pdf", "sha256": _sha(base + ".pdf")}
        if c is None:
            c = ler_pdf(base + ".pdf")
        else:
            # O XML é a fonte dos valores; o PDF só completa o balanço de créditos, que ele traz
            # exato (injetado no mês impresso, saldo com 4 casas) e a NF3e não.
            try:
                p = ler_pdf(base + ".pdf")
            except Exception:  # PDF ilegível não derruba a conta lida do XML
                p = None
            if p:
                for k in ("injetado_mes_kwh", "saldo_creditos_kwh"):
                    if p.get(k) is not None:
                        c[k] = p[k]
                if p.get("injetado_mes_kwh") is not None:
                    _balanco(c)
    if c is None:
        return None
    c["arquivos"] = arquivos
    return c


_PREF_CONT = "período começa em"


def montar(pasta: str, anterior: dict | None = None) -> dict:
    """Lê todas as contas da pasta. Contas já lidas com os mesmos arquivos são reaproveitadas."""
    antigas = {c["referencia"]: c for c in (anterior or {}).get("contas", [])}
    bases = sorted({os.path.splitext(f)[0] for f in os.listdir(pasta)
                    if re.fullmatch(r"\d{4}-\d\d\.(pdf|xml)", f)})
    contas, novas, falhas = [], [], []
    for b in bases:
        ref = b
        caminho = os.path.join(pasta, b)
        try:  # sha e leitura no mesmo try: arquivo ilegivel (permissao, I/O) nao aborta a varredura
            shas = {ext: _sha(f"{caminho}.{ext}") for ext in ("xml", "pdf") if os.path.exists(f"{caminho}.{ext}")}
            velha = antigas.get(ref)
            mesmos = velha and {k: v["sha256"] for k, v in velha.get("arquivos", {}).items()} == shas
            if mesmos and (anterior or {}).get("schema") == SCHEMA:
                # mesmos arquivos: a conta (e a conferencia do usuario) se mantem; identificadores de
                # versoes antigas do indice (instalacao/nota fiscal) sao descartados
                contas.append({k: v for k, v in velha.items() if k not in ("instalacao", "nota_fiscal")})
                continue
            c = ler_conta(caminho)
        except Exception as e:  # só a classe do erro, sem dados
            falhas.append({"arquivo": b, "motivo": type(e).__name__})
            continue
        if c:
            # Arquivo novo ou trocado: o que o usuario conferiu era outro conteudo. Mesmos arquivos
            # relidos so porque o indice e' de um schema antigo: a conferencia se mantem.
            c["confirmada"] = bool(mesmos and velha.get("confirmada"))
            contas.append(c)
            if not mesmos:
                novas.append(ref)
    contas.sort(key=lambda c: c["referencia"])
    for c in contas:  # observações de continuidade são recalculadas a cada execução (não ficam no cache)
        v = c["validacao"]
        v["observacoes"] = [o for o in v["observacoes"] if not o.startswith(_PREF_CONT)]
        v["ok"] = not v["observacoes"]
    for a, b in zip(contas, contas[1:]):
        ia, ib = a.get("periodo", {}).get("fim"), b.get("periodo", {}).get("inicio")
        if ia and ib and ia != ib:
            b["validacao"]["observacoes"].append(f"{_PREF_CONT} {ib}, a conta anterior termina em {ia}")
            b["validacao"]["ok"] = False
    return {"schema": SCHEMA, "gerado_em": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "distribuidora": "EDP São Paulo", "contas": contas, "lidas_agora": novas, "falhas": falhas}


def referencia_do_arquivo(path: str) -> str | None:
    """'/x/2026-03.pdf' -> '2026-03'; nome fora do padrão AAAA-MM.pdf|xml -> None."""
    m = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])\.(?:pdf|xml)", os.path.basename(path))
    return f"{m.group(1)}-{m.group(2)}" if m else None


def gravar(pasta: str) -> dict:
    """Lê contas.json anterior (se íntegro), remonta e grava por .tmp + os.replace."""
    destino = os.path.join(pasta, "contas.json")
    anterior = None
    if os.path.exists(destino):
        try:
            with open(destino, encoding="utf-8") as f:
                anterior = json.load(f)
        except (OSError, ValueError):
            anterior = None
    resultado = montar(pasta, anterior)
    with open(destino + ".tmp", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=1)
    os.replace(destino + ".tmp", destino)
    return resultado
