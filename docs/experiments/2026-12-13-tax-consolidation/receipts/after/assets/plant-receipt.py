#!/usr/bin/env python3
"""Receipt for plant sales. Amounts are integer cents. Verified rates span 0 to 10,000 basis points."""
import sys

fields = ('unit_price_cents', 'quantity', 'rate_bps')
labels = ('tax', 'total')

def calculate(unit_price_cents, quantity, rate_bps):
    price = unit_price_cents
    rate = rate_bps
    if rate > 10000:
        sys.exit('rate exceeds verified range of 10000 basis points')
    subtotal = (price * quantity)
    _shared_2 = (subtotal * rate)
    tax = ((_shared_2 + 5000) // 10000)
    total = (subtotal + ((_shared_2 + 5000) // 10000))
    return (tax, total,)

if __name__ == '__main__':
    tokens = sys.argv[1:]
    if len(tokens) != len(fields):
        sys.exit('usage: ' + ' '.join(fields))
    if any(not text.isascii() or not (text[1:] if text.startswith('-') else text).isdecimal() for text in tokens):
        sys.exit('expected unsigned decimal integers')
    values = tuple(map(int, tokens))
    if any(value < 0 for value in values):
        sys.exit('expected nonnegative values')
    outputs = calculate(*values)
    if len(labels) != len(outputs):
        sys.exit('result count mismatch')
    for label, value in zip(labels, outputs):
        print(f'{label}={value}')
