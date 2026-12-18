"""Bounded Vietnamese ordinal grammar (1..999), independent of subject vocabulary.
Quoted titles are literal data. An unknown 'thứ ...' is present but unresolved.
"""
import re,unicodedata
DIGITS={'không':0,'một':1,'hai':2,'ba':3,'bốn':4,'năm':5,'sáu':6,'bảy':7,'tám':8,'chín':9}
UNITS={**DIGITS,'mốt':1,'tư':4,'lăm':5}
WORDS=set(UNITS)|{'mười','mươi','trăm','linh','lẻ','nhất'}
LIMIT=999

def tens(t):
 if len(t)==1:return DIGITS.get(t[0])
 if t[0]=='mười' and len(t)==2 and t[1] in UNITS and t[1] not in ('không','mốt'):return 10+UNITS[t[1]]
 if t==['mười']:return 10
 if len(t) in (2,3) and DIGITS.get(t[0],0)>=2 and t[1]=='mươi':
  return DIGITS[t[0]]*10+(UNITS[t[2]] if len(t)==3 and t[2] in UNITS and t[2]!='không' else 0 if len(t)==2 else -1000)
 return None

def number(t):
 if t==['nhất']:return 1
 if t==['mười']:return 10
 if 'trăm' not in t:return tens(t)
 if len(t)<2 or t[1]!='trăm' or not 1<=DIGITS.get(t[0],0)<=9:return None
 tail=t[2:]
 if not tail:return DIGITS[t[0]]*100
 if tail[0] in ('linh','lẻ'):
  if len(tail)!=2 or not 1<=DIGITS.get(tail[1],0)<=9:return None
  rest=DIGITS[tail[1]]
 else:
  rest=number(tail)
  if rest is None or not 10<=rest<100:return None
 return DIGITS[t[0]]*100+rest

def read(question,noun):
 q=unicodedata.normalize('NFC',question).casefold()
 q=re.sub(r'[“\"][^”\"]*[”\"]',lambda m:' '*len(m[0]),q)
 pattern=r'\b'+re.escape(noun)+r'\s+(?:hỏi\s+)?'
 for m in re.finditer(pattern,q):
  tail=q[m.end():]
  if (first:=re.match(r'đầu tiên\b',tail)):return {'present':True,'value':1,'span':[m.start(),m.end()+first.end()]}
  marker=re.match(r'(?:thứ|số)\b\s*',tail)
  offset=m.end()+(marker.end() if marker else 0)
  if marker:
   tail=tail[marker.end():]
   if marker[0].startswith('thứ') and re.match(r'(?:phát|cấp|yếu|tự)\b',tail):continue
   if marker[0].startswith('số') and re.match(r'(?:lượng|liệu|ca|người|lần|ngày|đo)\b',tail):continue
  elif not re.match(r'\d',tail):continue
  nmatch=re.match(r'-?\d+\b',tail)
  end=nmatch.end() if nmatch else None
  if nmatch:n=int(nmatch[0])
  else:
   tokens=[]
   for match in re.finditer(r'[^\W\d_]+',tail):
    w=match[0]
    if w not in WORDS:break
    tokens.append(w);end=match.end()
    if len(tokens)>6:break
   n=number(tokens) if tokens else None
  return {'present':True,'value':n if n is not None and 1<=n<=LIMIT else None,'span':[m.start(),offset+end] if n is not None and 1<=n<=LIMIT and end is not None else None}
 return {'present':False,'value':None}
