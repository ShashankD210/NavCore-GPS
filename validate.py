#!/usr/bin/env python3
"""Validate NavCore HTML files for common issues."""

import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
FILES = ['navcore.html']

errors = []
warnings = []

for fname in FILES:
    path = os.path.join(BASE, fname)
    if not os.path.exists(path):
        errors.append(f"MISSING: {fname}")
        continue

    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
        lines = content.split('\n')

    # Check basic structure
    if '<!DOCTYPE html>' not in content:
        errors.append(f"{fname}: Missing DOCTYPE")
    if '<html' not in content:
        errors.append(f"{fname}: Missing <html> tag")
    if '</html>' not in content:
        errors.append(f"{fname}: Missing </html> tag")
    if '<head>' not in content:
        errors.append(f"{fname}: Missing <head> tag")
    if '</head>' not in content:
        errors.append(f"{fname}: Missing </head> tag")
    if '<body>' not in content:
        errors.append(f"{fname}: Missing <body> tag")
    if '</body>' not in content:
        errors.append(f"{fname}: Missing </body> tag")

    # Check for unclosed tags (basic)
    open_tags = re.findall(r'<(?!\!)([a-zA-Z0-9]+)[^>]*>', content)
    close_tags = re.findall(r'</([a-zA-Z0-9]+)>', content)
    # Self-closing tags that are okay
    self_closing = {'meta', 'link', 'br', 'hr', 'img', 'input', 'area', 'base', 'col', 'embed', 'param', 'source', 'track', 'wbr'}
    
    for tag in ['div', 'script', 'style', 'span', 'button', 'input', 'a', 'p']:
        open_count = sum(1 for t in open_tags if t.lower() == tag)
        close_count = sum(1 for t in close_tags if t.lower() == tag)
        if tag not in self_closing and open_count != close_count:
            warnings.append(f"{fname}: Possible unclosed <{tag}> tags (open={open_count}, close={close_count})")

    # Check for bare URLs in fetch (might indicate CORS issues)
    fetch_urls = re.findall(r"fetch\(['\"]([^'\"]+)['\"]\)", content)
    for url in fetch_urls:
        if url.startswith('http') and 'nominatim' not in url and 'osrm' not in url and 'anthropic' not in url and 'openrouteservice' not in url and 'ipapi' not in url:
            warnings.append(f"{fname}: External fetch to {url} — verify CORS/availability")

    # Check for console.log (should be removed in production)
    console_logs = re.findall(r'console\.log\(', content)
    if console_logs:
        warnings.append(f"{fname}: {len(console_logs)} console.log statements found")

    # Check for empty function bodies
    empty_funcs = re.findall(r'function\s+\w+\([^)]*\)\s*\{\s*\}', content)
    if empty_funcs:
        warnings.append(f"{fname}: Empty functions found: {empty_funcs}")

    # Check for undefined variables in JS (basic)
    if 'var ' in content and 'use strict' in content:
        # In strict mode, implicit globals are errors
        implicit_globals = re.findall(r'(?<!var\s)(?<!let\s)(?<!const\s)(\w+)\s*=', content)
        if implicit_globals:
            warnings.append(f"{fname}: Potential implicit globals in strict mode")

    # Check for duplicate IDs
    ids = re.findall(r'id="([^"]+)"', content)
    seen = set()
    for id_val in ids:
        if id_val in seen:
            errors.append(f"{fname}: Duplicate ID '{id_val}'")
        seen.add(id_val)

    # Check for missing alt attributes on images
    imgs = re.findall(r'<img[^>]*>', content)
    for img in imgs:
        if 'alt=' not in img:
            warnings.append(f"{fname}: Image missing alt attribute")

    # Check for inline onclick handlers (security concern)
    onclicks = re.findall(r'onclick="[^"]*"', content)
    if onclicks:
        warnings.append(f"{fname}: {len(onclicks)} inline onclick handlers found")

    print(f"✓ Checked {fname} ({len(content)} bytes, {len(lines)} lines)")

print("\n" + "="*60)
if errors:
    print(f"ERRORS ({len(errors)}):")
    for e in errors:
        print(f"  ✗ {e}")
else:
    print("✓ No critical errors found")

if warnings:
    print(f"\nWARNINGS ({len(warnings)}):")
    for w in warnings:
        print(f"  ⚠ {w}")
else:
    print("✓ No warnings")

print("="*60)
if errors:
    sys.exit(1)
else:
    print("\n✓ All files passed validation")
    sys.exit(0)
