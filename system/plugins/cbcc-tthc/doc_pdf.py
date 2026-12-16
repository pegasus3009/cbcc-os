"""Đọc PDF danh mục TTHC (mẫu Thông báo của UBND TP.HCM) thành danh sách dòng thô.

Cần pdfplumber; máy chưa có thì plugin báo dùng bản JSON hoặc Excel."""
import re, sys, json
import pdfplumber
HEAD = re.compile(r'^([IVXL]+)\.?$')
def doc(path):
    rows, so = [], ''
    with pdfplumber.open(path) as p:
        for pg in p.pages:
            for t in pg.extract_tables():
                for r in t:
                    if not r or len(r) < 14: continue
                    c = [re.sub(r'\s+', ' ', (x or '')).strip() for x in r]
                    if HEAD.match(c[0]) and c[1]:
                        so = re.sub(r'^Thủ tục hành chính thuộc phạm vi chức năng quản lý của\s*', '', c[1]); continue
                    if (re.match(r'^\d+(\.\d+)+$', c[1]) or (c[0].isdigit() and not c[1])) and c[2]:
                        rows.append(dict(stt=c[0], so=so, ma=c[1], ten=c[2], lv=c[3], cot=[c[k] == 'X' for k in range(4, 10)],
                                         qd=c[10], tt=c[11] == 'X', mp=c[12] == 'X', pdg=c[13] == 'X'))
    return rows
if __name__ == '__main__':
    rows = doc(sys.argv[1])
    json.dump(rows, open(sys.argv[2], 'w'), ensure_ascii=False)
    print(len(rows))
