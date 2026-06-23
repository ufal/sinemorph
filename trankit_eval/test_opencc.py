import opencc

s2t = opencc.OpenCC('s2t')
t2s = opencc.OpenCC('t2s')

s = '“四百万日本人可能错了”。'
t = s2t.convert(s)
print(f's2t: {s} -> {t}')

t2 = '「四百萬日本人可能錯了」。'
s2 = t2s.convert(t2)
print(f't2s: {t2} -> {s2}')
