"""Literal conversation operations and clause boundaries, never medical inference."""
import re
import unicodedata
def unquoted_matches(pattern, text):
 """Match syntax outside literal titles; offsets refer to the original text."""
 quoted=[m.span() for m in re.finditer(r'[“\"][^”\"]+[”\"]',text)]
 return [m for m in re.finditer(pattern,text,re.I) if not any(a<=m.start()<b for a,b in quoted)]


def request_surface(q):
 """Remove conversational framing, never content conditions or quoted titles."""
 text=unicodedata.normalize('NFC',q).strip()
 text=re.sub(r'^(?:xin chào|chào(?:\s+bạn(?:\s+nhé)?)?|hello|hi|hey)\s*[,;:!-]\s+','',text,flags=re.I)
 text=re.sub(r'^(?:bạn\s+)?cho\s+(?:tôi|mình|em)\s+hỏi(?:\s+về)?\s*[,:]?\s*','',text,flags=re.I)
 text=re.sub(r'^(?:tôi|mình|em)\s+(?:vẫn\s+)?(?:chưa|không)\s+hiểu\s*[,;:]\s*','',text,flags=re.I)
 text=re.sub(r'^(?:(?:hãy|vui lòng|bây giờ|bạn có thể)\s+)+','',text,flags=re.I)
 # Remove only generic source framing with an explicit delimiter. A named
 # textbook/title ("Theo giáo trình Dengue, ...") remains literal subject data.
 text=re.sub(r'^(?:theo|dựa trên)\s+(?:giáo trình|tài liệu|nguồn(?: tài liệu)?)(?:\s+(?:trong|của)\s+thư viện)?\s*[,：:]\s*','',text,flags=re.I)
 text=re.sub(r'\s+(?:giúp|cho)\s+(?:tôi|mình|em)\s*[.!?]*$','',text,flags=re.I)
 text=re.sub(r'^(giải thích|diễn giải|trình bày)(?:\s+lại)?\s+(?:câu trả lời|nội dung)(?:\s+(?:đó|này|trước|vừa rồi|ở trên))?\s+(?:cho|một cách)\s+(?:đơn giản|dễ hiểu|rõ ràng|ngắn gọn|chi tiết)(?:\s+hơn)?[.!?]*$',r'\1',text,flags=re.I)
 text=re.sub(r'^(giải thích|diễn giải|trình bày)(?:\s+lại)?\s+(?:đơn giản|dễ hiểu|rõ ràng|ngắn gọn|chi tiết|kỹ)(?:\s+hơn)?(?:\s+về)?(?:\s+|[.!?]*$)',r'\1 ',text,flags=re.I)
 return text.strip()

def explanation_followup(q):
 return bool(re.fullmatch(r'(?:giải thích|diễn giải|trình bày)(?:\s+(?:thêm|lại))?[.!?]*',request_surface(q),re.I))


def greeting(q):
 """Whole-utterance greetings only; never swallow a question after a greeting."""
 return bool(re.fullmatch(r'(?:xin chào|chào(?: bạn(?: nhé)?)?|hello|hi|hey|good morning|good evening)[.!?\s]*',q.strip(),re.I))


def history_request(q):
 text=re.sub(r'^(?:(?:hãy|vui lòng)\s+)+','',q.strip(),flags=re.I)
 if re.search(r'\b(giải thích|bổ sung|kiến thức mới|cho thêm)\b',text,re.I):return None
 if re.match(r'^(?:tóm tắt|tổng hợp)\s+(?:nội dung|lịch sử|những gì|các nội dung)\s+(?:đã|vừa|hội thoại)',text,re.I):return {'kind':'summary','plural':True}
 if re.match(r'^(?:nhắc|đọc|chép|trích)\s+lại\s+(?:(?:nguyên văn|nguyên|đúng)\s+)?(?:câu trả lời|lời trả lời|trả lời của)',text,re.I):return {'kind':'assistant_exact','plural':False}
 if (re.match(r'^(?:nhắc|đọc|chép|trích)\s+lại\s+(?:(?:nguyên văn|nguyên|đúng)\s+)?(?:câu hỏi|những câu|câu (?:tôi|mình|em) (?:đã )?hỏi)',text,re.I)
    or re.match(r'^(?:liệt kê (?:các |những )?câu hỏi|tôi đã hỏi)',text,re.I)
    or re.match(r'^nhắc lại\s+(?:hai|ba|\d+)\s+câu hỏi\s+vừa rồi',text,re.I)
     or re.match(r'^câu hỏi\s+(?:thứ \w+|đầu tiên|cuối cùng)\s+của (?:tôi|mình|em)\s+là gì',text,re.I)):
  counted=re.match(r'^nhắc lại\s+(hai|ba|\d+)\s+câu hỏi\s+vừa rồi',text,re.I)
  count=({'hai':2,'ba':3}.get(counted[1].casefold()) or int(counted[1])) if counted else None
  return {'kind':'user_exact','plural':bool(counted or re.search(r'những câu|các câu|liệt kê|tôi đã hỏi',text,re.I)),**({'count':count} if counted else {})}
 return None


def clauses(text, *, include_contraindications=False, qualifiers_only=False):
 """Split only unquoted markers with a body; retain original spans verbatim.
 A quoted title may contain 'khi/nếu/đối với'. Ambiguous names should be quoted.
 Entity parsing uses all boundaries; validation filters interrogative tails and
 additionally retains the pre-existing contraindication obligation.
 """
 markers=r'trong điều kiện|trong trường hợp|đối với|ngoại trừ|không áp dụng|khi|nếu'
 # Preserve the validator's existing contraindication obligation without making
 # a subject such as "chống chỉ định của BCG" disappear from entity extraction.
 if include_contraindications:markers+=r'|chống chỉ định'
 matches=unquoted_matches(r'(?<!\S)(?:'+markers+r')\s+\S',text)
 if qualifiers_only:
  # "tiêm khi nào?" asks for a time, not a qualifier. Keep its extraction
  # boundary for entity parsing, but do not require those literal words in a query.
  matches=[m for m in matches if not re.match(r'(?:khi|trong trường hợp|trong điều kiện)\s+nào\b',text[m.start():],re.I)]
 if not matches:return text,[]
 start=matches[0].start()
 return text[:start].strip(),[text[start:].strip(' .?!')]


def format_only(q):
 """Allow only whole, supported presentation operations; never new teaching.

 Unknown suffixes deliberately go through normal planning/verification. Do not
 use a denylist: 'giải thích lý do' is not covered by 'giải thích thêm'.
 """
 text=unicodedata.normalize('NFC',q).strip()
 text=re.sub(r'^(?:(?:hãy|vui lòng|bạn có thể)\s+)+','',text,flags=re.I)
 text=re.sub(r'\s+(?:giúp|cho)\s+(?:tôi|mình|em)\s*[.!?]*$','',text,flags=re.I)
 operation=r'(?:định dạng(?:\s+lại)?|trình bày lại|viết lại)'
 target=r'(?:câu trả lời|nội dung)(?:\s+(?:đó|này|trước|vừa rồi|ở trên))?'
 bullets=r'(?:(?:thành|dưới dạng|bằng)\s+)?gạch đầu dòng'
 return bool(re.fullmatch(operation+r'\s+'+target+r'(?:\s+'+bullets+r')?[.!?]*',text,re.I))
