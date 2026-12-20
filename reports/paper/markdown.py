#!/usr/bin/env python3
"""Writes paper.tex as GitHub Markdown: REPORT.md at the repository root, with each figure as a PNG beside its PDF.

    python reports/paper/markdown.py BUILD_DIR

BUILD_DIR holds paper.aux and paper.bbl from the last LaTeX build of paper.tex. They give the numbers of
sections, tables, figures and equations, and the formatted references, exactly as they appear in paper.pdf.
Formulas use GitHub's math syntax: $`...`$ inline and ```math blocks for displays. Tables with spanning
cells are written in HTML, the others as pipe tables. The script ends by comparing every number in the
LaTeX with the Markdown.
"""
import html
import pathlib
import re
import subprocess
import unicodedata
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'REPORT.md'
FIGURES = 'reports/paper/figures'          # as seen from REPORT.md
BUILD = pathlib.Path(sys.argv[1])

src = (HERE / 'paper.tex').read_text()
aux = (BUILD / 'paper.aux').read_text()
bbl = (BUILD / 'paper.bbl').read_text()


def group(s, i):
    """s[i] opens a {} or [] group: return its content and the index just after it."""
    o = s[i]
    c = {'{': '}', '[': ']'}[o]
    d, j = 0, i
    while j < len(s):
        if s[j] == '\\':
            j += 2
            continue
        if s[j] == o:
            d += 1
        elif s[j] == c:
            d -= 1
            if d == 0:
                return s[i + 1:j], j + 1
        j += 1
    raise ValueError('unbalanced: ' + s[i:i + 60])


def arg(s, name):
    k = s.index('\\' + name)
    return group(s, k + len(name) + 1)[0]


# Numbers of labels, as printed in paper.pdf
labels = {}
for m in re.finditer(r'\\newlabel\{([^}]*)\}\{', aux):
    labels[m.group(1)] = group(aux, m.end())[0]

# Citation labels and formatted references
cites, refs = {}, []
for item in bbl.split('\\end{thebibliography}')[0].split('\\bibitem')[1:]:
    lab, k = group(item, 0)
    key, k = group(item, k)
    lab = re.sub(r'\\natexlab\{(\w)\}', r'\1', lab).replace('~', ' ').replace('{', '').replace('}', '')
    m = re.match(r'(.*?)\((\d{4}\w?)\)', lab)
    cites[key] = (m.group(1).strip(), m.group(2))
    refs.append(re.sub(r'\{\\em\s+', r'\\emph{', item[k:]).replace('\\newblock', ' '))

GREEK = {'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'varepsilon': 'ε', 'epsilon': 'ε', 'lambda': 'λ',
         'mu': 'μ', 'sigma': 'σ', 'tau': 'τ', 'pm': '±', 'times': '×', 'le': '≤', 'ge': '≥', 'approx': '≈'}
notes = []


def number_math(m):
    """Plain text for a formula that is only a signed number or similar, else None."""
    t = m.replace('{,}', ',').replace('\\,', '\u2009').replace('~', ' ').replace('\\%', '%')
    t = re.sub(r'\\(pm|times|le|ge|approx)\b\s*', lambda x: GREEK[x.group(1)], t)
    if re.fullmatch(r'[\d\s.,+\-−±×≤≥≈%<>=\u2009]+', t):
        return re.sub(r'-', '−', t).strip()
    return None


def html_math(m):
    t = number_math(m)
    if t is not None:
        return t
    t = re.sub(r'\\([A-Za-z]+)', lambda x: GREEK.get(x.group(1), '\\' + x.group(1)), m)
    t = re.sub(r'([_^])\{([^}]*)\}|([_^])(\S)', lambda x: ('<sub>%s</sub>' if (x.group(1) or x.group(3)) == '_' else '<sup>%s</sup>') % (x.group(2) or x.group(4)), t)
    if '\\' in t or '{' in t:
        raise ValueError('formula too complex for an HTML table cell: ' + m)
    return t.replace('-', '−')


def text(s, mode='md'):
    """LaTeX running text to Markdown (mode 'md') or to HTML for table cells (mode 'html')."""
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch == '\\':
            m = re.match(r'\\([A-Za-z]+|.)', s[i:])
            name = m.group(1)
            i += len(m.group(0))
            if not name.isalpha():
                if name in '%&#':
                    out.append(html.escape(name) if mode == 'html' else name)
                elif name == '_':
                    out.append('_' if mode == 'html' else '\\_')
                elif name == '$':
                    out.append('$' if mode == 'html' else '\\$')
                elif name in ' ,':
                    out.append(' ')
                elif name in '@-/':
                    pass
                elif name in '\'`^"~':                    # accents, as in \'e
                    if s[i] == '{':
                        a, i = group(s, i)
                    else:
                        a, i = s[i], i + 1
                    out.append(unicodedata.normalize('NFC', a + {"'": '\u0301', '`': '\u0300', '^': '\u0302', '"': '\u0308', '~': '\u0303'}[name]))
                else:
                    raise ValueError('\\' + name)
                continue
            if name in ('ref', 'eqref'):
                a, i = group(s, i)
                out.append(labels[a] if name == 'ref' else '(%s)' % labels[a])
            elif name in ('citep', 'citet'):
                opt = None
                if s[i] == '[':
                    opt, i = group(s, i)
                a, i = group(s, i)
                keys = [k.strip() for k in a.split(',')]
                if name == 'citet':
                    out.append('; '.join('%s (%s)' % cites[k] for k in keys))
                else:
                    out.append('(' + '; '.join('%s, %s' % cites[k] for k in keys) + (', ' + text(opt, mode) if opt else '') + ')')
            elif name == 'emph':
                a, i = group(s, i)
                out.append(('<em>%s</em>' if mode == 'html' else '*%s*') % text(a, mode))
            elif name in ('code', 'texttt'):
                a, i = group(s, i)
                a = re.sub(r'\\([_%&#$])', r'\1', a)
                out.append('<code>%s</code>' % html.escape(a) if mode == 'html' else '`%s`' % a)
            elif name == 'href':
                u, i = group(s, i)
                a, i = group(s, i)
                u = u.replace('\\#', '#').replace('\\%', '%')
                out.append('<a href="%s">%s</a>' % (u, text(a, mode)) if mode == 'html' else '[%s](%s)' % (text(a, mode), u))
            elif name == 'url':
                u, i = group(s, i)
                out.append('<a href="%s">%s</a>' % (u, html.escape(u)) if mode == 'html' else '<%s>' % u)
            elif name == 'footnote':
                a, i = group(s, i)
                notes.append(text(a, mode))
                out.append('[^%d]' % (footnote_count() ))
            elif name == 'quad':
                out.append('&emsp;')
                while i < len(s) and s[i] in ' \n':
                    i += 1
            elif name == 'dots':
                out.append('…')
            elif name == 'phantom':
                _, i = group(s, i)
            elif name == 'natexlab':                      # year suffix in the references, as in 2026a
                a, i = group(s, i)
                out.append(a)
            elif name == 'penalty':                       # line-break hint in the references
                i = re.match(r'\s*-?\d+', s[i:]).end() + i
            elif name == 'addlinespace':
                if i < len(s) and s[i] == '[':
                    _, i = group(s, i)
            elif name in ('centering', 'small', 'footnotesize', 'noindent', 'FloatBarrier', 'groupspace', 'toprule',
                          'midrule', 'bottomrule', 'par'):
                while i < len(s) and s[i] in ' \n':
                    i += 1
            else:
                raise ValueError('\\' + name + ' in: ' + s[max(0, i - 60):i + 20])
        elif ch == '$':
            j = i + 1
            while s[j] != '$' or s[j - 1] == '\\':
                j += 1
            m = s[i + 1:j]
            i = j + 1
            if mode == 'html':
                out.append(html_math(m))
            else:
                t = number_math(m)
                out.append(t if t is not None else '$`%s`$' % ' '.join(m.split()))
        elif ch == '~':
            out.append(' ')
            i += 1
        elif s.startswith('---', i):
            out.append('—')
            i += 3
        elif s.startswith('--', i):
            out.append('–')
            i += 2
        elif s.startswith('``', i):
            out.append('“')
            i += 2
        elif s.startswith("''", i):
            out.append('”')
            i += 2
        elif ch == '`':
            out.append('‘')
            i += 1
        elif ch in '{}':
            i += 1
        elif ch == '*' and mode == 'md':
            out.append('\\*')
            i += 1
        elif ch in '<>&' and mode == 'html':
            out.append(html.escape(ch))
            i += 1
        else:
            out.append(ch)
            i += 1
    return re.sub(r'\s+', ' ', ''.join(out))


_fn = [0]


def footnote_count():
    _fn[0] += 1
    return _fn[0]


def paragraph(s):
    t = text(s).strip()
    if not t:
        return ''
    defs = ''.join('\n\n[^%d]: %s' % (_fn[0] - len(notes) + k + 1, n.strip()) for k, n in enumerate(notes))
    notes.clear()
    return t + defs


def columns(spec):
    out, i = [], 0
    while i < len(spec):
        c = spec[i]
        if c in '@>':
            i = group(spec, i + 1)[1]
        elif c in 'lrc':
            out.append(c)
            i += 1
        elif c in 'Lp':
            out.append('l')
            i = group(spec, i + 1)[1]
        elif c in ' |':
            i += 1
        else:
            raise ValueError('column spec ' + spec)
    return out


def cells(row):
    parts, cur, i = [], '', 0
    while i < len(row):
        if row[i] == '\\':
            cur += row[i:i + 2]
            i += 2
            continue
        if row[i] == '&':
            parts.append(cur)
            cur = ''
        else:
            cur += row[i]
        i += 1
    parts.append(cur)
    out = []
    for p in parts:
        p = p.strip()
        if p.startswith('\\multicolumn'):
            n, k = group(p, len('\\multicolumn'))
            spec, k = group(p, k)
            body, k = group(p, k)
            out.append((int(n), columns(spec)[0], body))
        else:
            out.append((1, None, p))
    return out


def table(block):
    cap = arg(block, 'caption')
    num = labels[arg(block, 'label')]
    m = re.search(r'\\begin\{(tabular\*?)\}', block)
    k = m.end()
    if m.group(1) == 'tabular*':
        k = group(block, k)[1]
    spec, k = group(block, k)
    end = block.index('\\end{%s}' % m.group(1))
    body = re.sub(r'\\cmidrule(\([a-z]*\))?\{[^}]*\}', '', block[k:end])
    body = re.sub(r'\\(toprule|bottomrule|groupspace)', '', body)
    head, rows = body.split('\\midrule')
    split = lambda part: [cells(r) for r in re.split(r'\\\\', part) if r.strip()]
    head, rows, al = split(head), split(rows), columns(spec)
    after = text(re.sub(r'\\end\{table\}', '', block[end + len('\\end{%s}' % m.group(1)):])).strip()
    out = ['**Table %s.** %s' % (num, text(cap))]
    if any(n > 1 for r in head + rows for n, _, _ in r):
        h = ['<table>', '<thead>']
        for tag, part in (('th', head), ('td', rows)):
            if tag == 'td':
                h += ['</thead>', '<tbody>']
            for r in part:
                cols, c = [], 0
                for n, a, body in r:
                    a = a or al[c]
                    attr = (' colspan="%d"' % n if n > 1 else '') + ' align="%s"' % {'l': 'left', 'r': 'right', 'c': 'center'}[a]
                    cols.append('<%s%s>%s</%s>' % (tag, attr, text(body, 'html').strip(), tag))
                    c += n
                assert c == len(al), (num, r)
                h.append('<tr>' + ''.join(cols) + '</tr>')
        h += ['</tbody>', '</table>']
        out.append('\n'.join(h))
    else:
        # a header set on two lines becomes one line per column
        top = [(1, None, ' '.join(r[c][2].strip() for r in head if r[c][2].strip())) for c in range(len(al))]
        line = lambda r: '| ' + ' | '.join(text(b).strip().replace('|', '\\|') for _, _, b in r) + ' |'
        rule = '| ' + ' | '.join({'l': ':--', 'r': '--:', 'c': ':-:'}[a] for a in al) + ' |'
        out.append('\n'.join([line(top), rule] + [line(r) for r in rows]))
    if after:
        out.append(after)
    return '\n\n'.join(out)


def figure(block):
    name = re.search(r'\\includegraphics(\[[^]]*\])?\{([^}]*)\}', block).group(2)
    num = labels[arg(block, 'label')]
    return '![Figure %s](%s/%s.png)\n\n**Figure %s.** %s' % (num, FIGURES, name, num, text(arg(block, 'caption')))


def display(block, env):
    body = block.split('\\begin{%s}' % env)[1].split('\\end{%s}' % env)[0]
    out = []
    for line in (re.split(r'\\\\', body) if env == 'align' else [body]):
        lab = re.search(r'\\label\{([^}]*)\}', line)
        line = re.sub(r'\\label\{[^}]*\}', '', line).replace('&', '')
        out.append('```math\n%s \\tag{%s}\n```' % (' '.join(line.split()), labels[lab.group(1)]))
    return '\n\n'.join(out)


# Title block, from the preamble
title = text(arg(src, 'title'))
author = arg(src, 'author')
thanks = arg(author, 'thanks')
names = [text(re.sub(r'\\thanks\{.*\}', '', a, flags=re.S)).strip() for a in author.split('\\and')]
date = [text(p).strip() for p in re.split(r'\\\\\[[^]]*\]', arg(src, 'date'))]
blocks = ['# ' + title,
          '%s<sup>\\*</sup>, %s' % (names[0], ', '.join(names[1:-1]) + ' and ' + names[-1]),
          '  \n'.join(date),
          '<sup>\\*</sup>' + text(thanks).strip()]

# Body
body = src.split('\\begin{document}')[1].split('\\end{document}')[0]
body = body.replace('% Biographies of the four authors, and contact details of the other three, can be added here.', '@@BIOS@@')
body = '\n'.join(re.sub(r'(?<!\\)%.*$', '', l) if not l.lstrip().startswith('%') else '' for l in body.split('\n'))
body = re.sub(r'\\renewcommand\{\\thetable\}\{[^\n]*\n|\\makeatletter.*?\\makeatother', '', body)   # appendix table numbers come from paper.aux
token = re.compile(r'\\begin\{(abstract|figure|table|equation|align|proposition|proof)\}|\\(section|subsection)(\*?)\{|\\appendix|\\maketitle|\\FloatBarrier|\\bibliographystyle\{[^}]*\}|\\bibliography\{[^}]*\}|@@BIOS@@')
sec = sub = 0
appendix = False
i = 0
while True:
    m = token.search(body, i)
    chunk = body[i:m.start()] if m else body[i:]
    for p in re.split(r'\n\s*\n', chunk):
        if p.strip():
            blocks.append(paragraph(p))
    if not m:
        break
    t = m.group(0)
    if m.group(1):
        env = m.group(1)
        end = body.index('\\end{%s}' % env, m.end()) + len('\\end{%s}' % env)
        block = body[m.start():end]
        inner = block[len('\\begin{%s}' % env):-len('\\end{%s}' % env)]
        if env == 'abstract':
            blocks += ['## Abstract'] + [paragraph(p) for p in re.split(r'\n\s*\n', inner) if p.strip()]
        elif env == 'figure':
            blocks.append(figure(block))
        elif env == 'table':
            blocks.append(table(block))
        elif env in ('equation', 'align'):
            blocks.append(display(block, env))
        elif env == 'proposition':
            lab = re.search(r'\\label\{([^}]*)\}', inner)
            blocks.append('**Proposition %s.** %s' % (labels[lab.group(1)], paragraph(re.sub(r'\\label\{[^}]*\}', '', inner))))
        elif env == 'proof':
            blocks.append('*Proof.* %s ∎' % paragraph(inner))
        i = end
    elif m.group(2):
        head, i = group(body, m.end() - 1)
        lab = re.match(r'\s*\\label\{([^}]*)\}', body[i:])
        if lab:
            i += lab.end()
        if m.group(3):
            blocks.append('## ' + text(head))
            continue
        if m.group(2) == 'section':
            sec, sub = sec + 1, 0
            num = chr(64 + sec) if appendix else str(sec)
            blocks.append(('## Appendix %s. %s' if appendix else '## %s. %s') % (num, text(head)))
        else:
            sub += 1
            num = '%s.%d' % (chr(64 + sec) if appendix else sec, sub)
            blocks.append('### %s %s' % (num, text(head)))
        if lab:
            assert labels[lab.group(1)] == num, (lab.group(1), labels[lab.group(1)], num)
    elif t == '\\appendix':
        appendix, sec = True, 0
        i = m.end()
    elif t.startswith('\\bibliography{'):
        blocks += ['## References'] + ['- ' + text(r).strip() for r in refs]
        i = m.end()
    elif t == '@@BIOS@@':
        blocks.append('<!-- Biographies of the four authors, and contact details of the other three, can be added here. -->')
        i = m.end()
    else:
        i = m.end()

md = '\n\n'.join(b for b in blocks if b.strip()) + '\n'
OUT.write_text(md)


# Figures as PNG, for GitHub
def png(pdf):
    subprocess.run(['gs', '-q', '-dSAFER', '-dBATCH', '-dNOPAUSE', '-sDEVICE=png16m', '-r200', '-dTextAlphaBits=4',
                    '-dGraphicsAlphaBits=4', '-sOutputFile=%s' % pdf.with_suffix('.png'), str(pdf)], check=True)


used = re.findall(r'\]\((%s/[^)]+\.png)\)' % re.escape(FIGURES), md)
with ThreadPoolExecutor(6) as ex:
    list(ex.map(png, [ROOT / u.replace('.png', '.pdf') for u in used]))
missing_files = [u for u in used if not (ROOT / u).exists()]

# Check: every number in the LaTeX body appears as often in the Markdown
def numbers(t):
    t = t.replace('−', '-').replace('{,}', ',')
    return Counter(re.findall(r'(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?', t))

tex = src.split('\\begin{document}')[1]
tex = re.sub(r'(?<!\\)%.*', '', tex)
tex = re.sub(r'\\begin\{tabular\*?\}(\{\\linewidth\})?\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}', '', tex)
tex = re.sub(r'\\(addlinespace|\\)\[[^]]*\]', '', tex)
tex = re.sub(r'\\multicolumn\{\d+\}\{[^{}]*(\{[^}]*\})?\}', '', tex)
tex = re.sub(r'\\(e?q?ref)\{([^}]*)\}', lambda x: labels[x.group(2)], tex)
tex = re.sub(r'\\cite[pt](\[[^]]*\])?\{([^}]*)\}', lambda x: (x.group(1) or '') + ' '.join(cites[k.strip()][1] for k in x.group(2).split(',')), tex)
tex = re.sub(r'\\cmidrule(\([a-z]*\))?\{[^}]*\}', '', tex)
tex = re.sub(r'\\phantom\{[^}]*\}', '', tex)                  # invisible digits that align table columns
plain = re.sub(r'<!--.*?-->', '', md, flags=re.S)
plain = re.sub(r'\]\([^)]*\)', ']', plain)
plain = re.sub(r'\\tag\{[^}]*\}', '', plain)
a, b = numbers(tex), numbers(plain)
for r in refs:                                   # the reference list comes from the .bbl, not from paper.tex
    a += numbers(re.sub(r'\\url\{[^}]*\}|\\href\{[^}]*\}|\\penalty-?\d+', '', r))
lost = a - b
outside = re.sub(r'\$`.*?`\$|```math.*?```|`[^`]*`|<[^>]+>|\]\([^)]*\)', '', md, flags=re.S)
print('%s: %d lines, %d figures (%d missing), %d tables, %d displayed equations, %d references'
      % (OUT.name, md.count('\n'), len(used), len(missing_files), md.count('**Table '), md.count('```math'), len(refs)))
print('numbers in the LaTeX missing from the Markdown:', dict(lost) or 'none')
print('extra numbers in the Markdown (headings, captions, tags, notes):', sum((b - a).values()))
print('LaTeX commands left outside formulas:', sorted(set(re.findall(r'\\[A-Za-z]+', outside))) or 'none')
