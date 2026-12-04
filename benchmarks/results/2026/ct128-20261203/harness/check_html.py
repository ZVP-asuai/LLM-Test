#!/usr/bin/env python3
"""check_html.py — минимальная проверка собранной страницы: вложенность тегов, дубли id, ключевые числа.

    python -I check_html.py <html>
"""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
text = Path(sys.argv[1]).read_text(encoding='utf-8')
errors, stack, ids = [], [], []


class Check(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == 'id':
                ids.append(v)
        if tag not in VOID:
            stack.append(tag)

    def handle_endtag(self, tag):
        if not stack or stack[-1] != tag:
            errors.append(f'ожидался </{stack[-1] if stack else "—"}>, получен </{tag}> (позиция {self.getpos()}); открытые: {stack[-6:]}')
        else:
            stack.pop()


c = Check()
c.feed(text)
c.close()
if stack:
    errors.append(f'не закрыты: {stack}')
dup = sorted({i for i in ids if ids.count(i) > 1})
if dup:
    errors.append(f'дубли id: {dup}')
# ссылки на локальные файлы должны существовать
page = Path(sys.argv[1]).resolve()
for href in re.findall(r'href="([^"#]+)"', text):
    if href.startswith(('http:', 'https:', 'mailto:')):
        continue
    target = (page.parent / href).resolve()
    if not target.exists():
        errors.append(f'нет локальной цели: {href}')
body = re.sub(r'<[^>]+>', ' ', text)
for needle in sys.argv[2:]:
    if needle not in body:
        errors.append(f'нет текста: {needle}')
print('\n'.join(errors) if errors else f'OK: {len(text)} байт, {len(ids)} id, теги сбалансированы, локальные ссылки существуют')
sys.exit(1 if errors else 0)
