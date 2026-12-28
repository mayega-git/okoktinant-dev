#!/usr/bin/env python3
"""Convertit un Markdown du depot en corps LaTeX mis a la charte (pandoc requis).

Usage (depuis la racine) :
  python3 charte/md2tex.py docs/DEPLOIEMENT.md deploiement.tex
  python3 charte/md2tex.py cahier_developpement.md cahier_developpement_corps.tex
Les titres "##", "###", "####" deviennent \\depsection, \\depsubsection, \\depsubsubsection,
definis par le document qui inclut le fichier.
"""
import json
import re
import subprocess
import sys

ESC = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "#": r"\#",
       "_": r"\_", "%": r"\%", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def code(text):
    out = []
    previous = ""
    for c in text:
        if c.isupper() and previous.islower() and len(text) > 24:
            out.append(r"\allowbreak{}")
        previous = c
        out.append(ESC.get(c, c))
        if c in "/_.=:,@":
            out.append(r"\allowbreak{}")
        elif c == "-":
            out.append(r"{}\allowbreak{}")
    return r"\texttt{" + "".join(out) + "}"


def plain(node):
    """Texte brut d'un noeud pandoc, pour estimer la largeur des colonnes."""
    if isinstance(node, list):
        return "".join(plain(n) for n in node)
    if not isinstance(node, dict):
        return ""
    kind, value = node.get("t"), node.get("c")
    if kind == "Str":
        return value
    if kind == "Space":
        return " "
    if kind == "Code":
        return value[1]
    return plain(value) if value is not None else ""


def set_widths(table):
    """Colonnes a largeur fixe, proportionnelles au contenu, pour que le texte revienne a la ligne."""
    _, _, colspecs, head, bodies, _ = table["c"]
    rows = list(head[1])
    for body in bodies:
        rows += body[2] + body[3]
    lengths = [1] * len(colspecs)
    for row in rows:
        for i, cell in enumerate(row[1][: len(lengths)]):
            lengths[i] = max(lengths[i], len(plain(cell[4])))
    weights = [min(max(n, 9), 70) ** 0.75 for n in lengths]
    for spec, weight in zip(colspecs, weights):
        spec[1] = {"t": "ColWidth", "c": weight / sum(weights)}


def walk(node):
    if isinstance(node, list):
        return [walk(n) for n in node]
    if not isinstance(node, dict):
        return node
    if node.get("t") == "Table":
        set_widths(node)
    if node.get("t") == "Code":
        return {"t": "RawInline", "c": ["latex", code(node["c"][1])]}
    if node.get("t") == "Image":
        path = node["c"][2][0].removeprefix("../")
        return {"t": "RawInline", "c": ["latex", "\\includegraphics[width=\\linewidth,height=0.75\\textheight,keepaspectratio]{%s}" % path]}
    if node.get("t") == "CodeBlock":
        return {"t": "RawBlock", "c": ["latex", "\\begin{okcode}\n" + node["c"][1] + "\n\\end{okcode}"]}
    if node.get("t") == "Link":
        target = node["c"][2][0]
        if not target.startswith("http"):
            return {"t": "Span", "c": [["", [], []], walk(node["c"][1])]}
    return {k: walk(v) for k, v in node.items()}


def pandoc(args, data):
    return subprocess.run(["pandoc", *args], input=data, capture_output=True, text=True, check=True).stdout


def header_row(match):
    row = match.group(1).strip()
    if row.endswith(r"\\"):
        row = row[:-2]
    cells = [re.sub(r"\\begin\{minipage\}.*?\\raggedright|\\end\{minipage\}", "", c, flags=re.S).strip()
             for c in re.split(r"(?<!\\)&", row)]
    return "\\rowcolor{okvert}\n" + " & ".join(r"\okth{%s}" % c for c in cells) + " \\\\\n"


def main(src, dst):
    text = open(src, encoding="utf-8").read()
    # Le titre et le sommaire sont produits par le document LaTeX.
    text = re.sub(r"\A# .*\n", "", text)
    text = re.sub(r"^## Sommaire\n.*?(?=^## )", "", text, flags=re.S | re.M)
    text = re.sub(r"^(#{2,4}) \d+(\.\d+)*\.? ", r"\1 ", text, flags=re.M)
    tree = json.loads(pandoc(["-f", "gfm", "-t", "json"], text))
    tree["blocks"] = walk(tree["blocks"])
    tex = pandoc(["-f", "json", "-t", "latex", "--wrap=preserve"], json.dumps(tree))
    tex = re.sub(r"\\toprule(?:\\noalign\{\})?\n(.*?)\\midrule(?:\\noalign\{\})?\n", header_row, tex, flags=re.S)
    tex = re.sub(r"\\bottomrule(?:\\noalign\{\})?\n", "", tex)
    for old, new in (("subsection", "depsection"), ("subsubsection", "depsubsection"), ("paragraph", "depsubsubsection")):
        tex = re.sub(r"\\%s\{" % old, lambda m, n=new: "\\" + n + "{", tex)
    tex = tex.replace("\\begin{center}\\rule{0.5\\linewidth}{0.5pt}\\end{center}\n", "")
    # Le fond des lignes ne doit pas deborder du texte : marges de cellule conservees aux bords.
    tex = tex.replace("@{}", "")
    tex = re.sub(r"\\(line|column)width - (\d+)\\tabcolsep",
                 lambda m: "\\%swidth - %d\\tabcolsep" % (m.group(1), int(m.group(2)) + 2), tex)
    intro, sep, rest = tex.partition("\\depsection{")
    if intro.strip() and sep:
        tex = ("\\depavantpropos\n" + intro + sep + rest)
    open(dst, "w", encoding="utf-8").write(
        "%% Fichier genere par charte/md2tex.py a partir de %s : modifier le .md, pas ce fichier.\n\n%s" % (src, tex))


if __name__ == "__main__":
    main(*sys.argv[1:3])
