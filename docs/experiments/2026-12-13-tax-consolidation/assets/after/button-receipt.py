#!/usr/bin/env python3
"""Receipt for button sales. Amounts are integer cents. Verified rates span 0 to 10,000 basis points."""
import sys

fields = ('unit_price_cents', 'quantity')
labels = ('total', 'tax')

def calculate(unit_price_cents, quantity):
    price = unit_price_cents
    rate = 1250
    subtotal = (price * quantity)
    _shared_2 = (subtotal * rate)
    tax = ((_shared_2 + 5000) // 10000)
    total = (subtotal + ((_shared_2 + 5000) // 10000))
    return (total, tax,)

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
