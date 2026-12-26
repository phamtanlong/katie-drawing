"""Chia lại các bước vẽ của một bài (Easy Drawing Guides) theo thứ tự tổng thể -> chi tiết.

Quy trình cho một bài <id>:
  1. A = analyze(id)          -> ghi /tmp/dl/an_<id>.png: mỗi ô B<k> là bước gốc k, nét mới tô đỏ, số xanh = chỉ số nét i.
                                 Khóa của một nét là (k, i). bb(id) in kích thước/vị trí từng nét.
  2. Viết spec (dict) rồi gọi run(id, spec) -> ghi /tmp/dl/new_<id>.png (bảng các bước mới) và in thống kê.
     spec = {
       "groups": [["Tên bước tiếng Việt", [[k, i], ...]], ...],   # theo thứ tự vẽ mới, mỗi nét đúng 1 nhóm
       "splits": [ {"key":[k,i], "circle":[cx,cy,r] | "box":[x0,y0,x1,y1], "inside":[k2,i2], "outside":[k3,i3]} ],  # tùy chọn
       "uncovered": true   # tùy chọn: thêm các nét có trong hình cuối nhưng không thuộc nét mới nào, khóa (0, i)
     }
     Khi "uncovered" bật, gọi show_uncovered(id) để xem /tmp/dl/unc_<id>.png và chỉ số các nét (0, i).
  3. Lưu spec: save_spec(id, spec) -> cong-cu/spec/<id>.json (spec của 62 bài hiện có nằm ở đó)
  4. export(id) -> chạy lại spec đã lưu, ghi hinh-bai-ve/<id>/b01.jpg, b02.jpg... và trả về tên các bước
     để chép vào bai-ve-data.js.
Cần Python 3 + Pillow. Chạy: import sys; sys.path.insert(0, 'cong-cu'); import importlib; cb = importlib.import_module('chia-buoc')
"""
import os, re, json, io
from collections import deque
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

HB = '/Users/longpt/Documents/MyProject/Everything/DrawingLearning/hinh-bai-ve/'
OUTDIR = '/tmp/dl/'  # ảnh xem tạm (an_*, new_*, unc_*)
SPECDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'spec')
os.makedirs(OUTDIR, exist_ok=True)
GRAY, BLACK, RED = (196, 196, 196), (0, 0, 0), (198, 40, 40)
FB = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial Bold.ttf', 26)
FS = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 20)
FL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial Bold.ttf', 15)
A = {}
# Bài có hình cuối tô màu nhạt mà final_is_colored không nhận ra
COLORED_OVERRIDE = {'bunny': True}


def masks(im):
    r, g, b = im.split()
    ink = ImageChops.invert(ImageChops.darker(ImageChops.darker(r, g), b)).point(lambda v: min(255, v * 13 // 10))
    blue = ImageChops.subtract(b, r).point(lambda v: max(0, min(255, (v - 50) * 255 // 120)))
    new = ImageChops.multiply(ink, blue)
    old = ImageChops.subtract(ink, new)
    return ink, old, new


def components(mask, thr=60, minsize=15):
    w, h = mask.size; px = mask.load(); seen = bytearray(w * h); comps = []
    for y in range(h):
        for x in range(w):
            if seen[y * w + x] or px[x, y] < thr: continue
            q = deque([(x, y)]); seen[y * w + x] = 1; pts = []
            while q:
                cx, cy = q.popleft(); pts.append((cx, cy))
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx] and px[nx, ny] >= thr:
                            seen[ny * w + nx] = 1; q.append((nx, ny))
            if len(pts) >= minsize: comps.append(pts)
    return comps


def is_colored(im):
    s = ImageOps.contain(im, (120, 120)).convert('HSV').split()[1]
    return sum(1 for v in s.get_flattened_data() if v > 80) > 400


def _dark_frac(im):
    g = ImageOps.contain(im, (200, 200)).convert('L').get_flattened_data()
    return sum(1 for v in g if v < 230) / len(g)


def final_is_colored(last, prev):
    """Hình cuối là hình tô màu nếu có màu rõ, hoặc tô đậm hơn hẳn bước trước (tô xám/đen/màu nhạt)."""
    return is_colored(last) or _dark_frac(last) - _dark_frac(prev) > 0.05


def logo_box(img):
    W_, H_ = img.size; x0, y0 = int(0.8 * W_), int(0.93 * H_)
    full, _, _ = masks(img)
    # logo là một khối chữ nhật đặc; co 7px để xóa các nét vẽ mảnh nằm gần đó
    core = full.crop((x0, y0, W_, H_)).point(lambda v: 255 if v > 100 else 0).filter(ImageFilter.MinFilter(7))
    b = core.getbbox()
    if not b or b[2] - b[0] < 30: return None
    return (x0 + b[0] - 9, y0 + b[1] - 9, x0 + b[2] + 9, y0 + b[3] + 9)


def analyze(id_):
    n = len([f for f in os.listdir(HB + id_) if re.match(r'\d\d\.jpg$', f)])
    S_ = [Image.open(f'{HB}{id_}/{i:02d}.jpg').convert('RGB') for i in range(1, n + 1)]
    colored = COLORED_OVERRIDE.get(id_, final_is_colored(S_[-1], S_[-2]))
    ls = S_[:-1] if colored else S_
    comps = {}
    for k, s in enumerate(ls, 1):
        _, _, new = masks(s)
        for i, pts in enumerate(components(new)): comps[(k, i)] = pts
    lb = logo_box(ls[-1])
    if lb:
        for key in [k for k, pts in comps.items() if min(p[0] for p in pts) >= lb[0] - 3 and min(p[1] for p in pts) >= lb[1] - 3]:
            del comps[key]
    A[id_] = (S_, ls, colored, comps, lb)
    # bảng xem
    w = 460; cols = 4; rows = (len(ls) + cols - 1) // cols
    R = Image.new('RGB', (cols * w, rows * w), 'white'); d = ImageDraw.Draw(R)
    for k, s in enumerate(ls, 1):
        sc = w / max(s.size)
        im = s.resize((int(s.width * sc), int(s.height * sc))).convert('L').point(lambda v: 150 + v * 105 // 255).convert('RGB')
        dd = ImageDraw.Draw(im)
        for (kk, i), pts in comps.items():
            if kk != k: continue
            for x, y in pts[::2]: dd.point((x * sc, y * sc), fill=(220, 0, 0))
        for (kk, i), pts in comps.items():
            if kk != k: continue
            x, y = pts[len(pts) // 2]
            dd.text((x * sc + 3, y * sc - 8), f'{i}', fill=(0, 0, 200), font=FL, stroke_width=2, stroke_fill='white')
        x0, y0 = ((k - 1) % cols) * w, ((k - 1) // cols) * w
        R.paste(im, (x0, y0)); d.text((x0 + 6, y0 + 4), f'B{k}', fill='black', font=FB)
        d.rectangle((x0, y0, x0 + w - 1, y0 + w - 1), outline=(200, 200, 200))
    R.save(f'{OUTDIR}an_{id_}.png')
    print(id_, 'bước gốc (chỉ nét):', len(ls), '| có hình tô màu cuối:', colored, '| số nét:', len(comps))
    bb(id_)
    return A[id_]


def bb(id_, k=None):
    for key, pts in sorted(A[id_][3].items()):
        if k is not None and key[0] != k: continue
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        print(key, len(pts), (min(xs), min(ys), max(xs), max(ys)))


def _full(id_):
    S_, ls, colored, comps, lb = A[id_]
    src = ls[-1]
    if lb: src = src.copy(); ImageDraw.Draw(src).rectangle(lb, fill='white')
    return masks(src)[0]


def apply_splits(id_, splits):
    comps = A[id_][3]
    for sp in splits or []:
        key = tuple(sp['key'])
        if key not in comps: continue  # đã tách rồi
        pts = comps.pop(key)
        if 'circle' in sp:
            cx, cy, r = sp['circle']; pred = lambda x, y: (x - cx) ** 2 + (y - cy) ** 2 <= r * r
        else:
            x0, y0, x1, y1 = sp['box']; pred = lambda x, y: x0 <= x <= x1 and y0 <= y <= y1
        comps[tuple(sp['inside'])] = [p for p in pts if pred(*p)]
        comps[tuple(sp['outside'])] = [p for p in pts if not pred(*p)]


def owner_regions(id_):
    S_, ls, colored, comps, lb = A[id_]
    size = ls[0].size
    inks = [masks(s)[0].point(lambda v: 255 if v > 60 else 0) for s in ls]
    cont = [None] * len(ls); acc = inks[-1]
    for j in range(len(ls) - 1, -1, -1):
        acc = ImageChops.darker(acc, inks[j]); cont[j] = acc
    keys = sorted(comps); own = Image.new('L', size, 0)
    if len(keys) > 255: raise ValueError(f'{id_}: {len(keys)} nét, vượt quá 255 (mặt nạ 8 bit)')
    # nét vẽ sớm và còn tồn tại liên tục tới cuối thì giữ điểm ảnh; nét nháp bị xóa thì nhường cho nét vẽ sau
    for i in range(len(keys), 0, -1):
        k = keys[i - 1]; m = Image.new('L', size, 0); px = m.load()
        for x, y in comps[k]: px[x, y] = 255
        if k[0] > 0: m = ImageChops.multiply(m, cont[k[0] - 1])
        own.paste(i, mask=m.filter(ImageFilter.MaxFilter(3)))
    for _ in range(2):
        grown = own.filter(ImageFilter.MaxFilter(3))
        own.paste(grown, mask=own.point(lambda v: 255 if v == 0 else 0))
    return keys, own


def add_uncovered(id_, minsize=8):
    comps = A[id_][3]
    for k in [k for k in comps if k[0] == 0]: del comps[k]
    full = _full(id_)
    keys, own = owner_regions(id_)
    unc = ImageChops.multiply(full, own.point(lambda v: 0 if v else 255))
    for i, pts in enumerate(components(unc, 100, minsize)): comps[(0, i)] = pts


def show_uncovered(id_):
    S_, ls, colored, comps, lb = A[id_]
    src = ls[-1]; sc = 1.4
    im = src.convert('L').point(lambda v: 170 + v * 85 // 255).convert('RGB').resize((int(src.width * sc), int(src.height * sc)))
    d = ImageDraw.Draw(im)
    for (k, i), pts in sorted(comps.items()):
        if k != 0: continue
        for x, y in pts: d.point((x * sc, y * sc), fill=(220, 0, 0))
        x, y = pts[len(pts) // 2]
        d.text((x * sc + 4, y * sc - 10), str(i), fill=(0, 0, 200), font=FL, stroke_width=2, stroke_fill='white')
    im.save(f'{OUTDIR}unc_{id_}.png'); bb(id_, 0)


def sheet(outs, labels, path, cell=320, gap=12, cap=34, cols=5):
    rows = (len(outs) + cols - 1) // cols; Wd = cols * cell + (cols + 1) * gap; Hd = rows * (cell + cap + gap) + gap
    C = Image.new('RGB', (Wd, Hd), 'white'); d = ImageDraw.Draw(C)
    for i, im in enumerate(outs):
        x = gap + (i % cols) * (cell + gap); y = gap + (i // cols) * (cell + cap + gap)
        t = ImageOps.contain(im, (cell - 8, cell - 8), Image.LANCZOS); C.paste(t, (x + (cell - t.width) // 2, y + (cell - t.height) // 2))
        d.rounded_rectangle((x, y, x + cell, y + cell + cap), radius=14, outline=(215, 215, 215), width=2)
        last = i == len(outs) - 1
        d.ellipse((x + 8, y + 8, x + 48, y + 48), fill=(233, 30, 99) if last else (255, 193, 7))
        d.text((x + 28, y + 28), str(i + 1), fill='white' if last else 'black', font=FB, anchor='mm')
        d.text((x + cell // 2, y + cell + cap // 2 - 4), labels[i], fill=(60, 60, 60), font=FS, anchor='mm')
    C.save(path)


def absorb_tails(own, full, steps=60):
    """Mực không thuộc nét nào nhưng nối liền với một nét (đuôi nét bị sót) thì đi theo bước của nét đó:
    loang dần từ các nét đã có, chỉ dọc theo mực. Mảnh mực đứng riêng vẫn để bước cuối (như cũ)."""
    ink = full.point(lambda v: 255 if v > 90 else 0)
    for _ in range(steps):
        free = ImageChops.multiply(ink, own.point(lambda v: 255 if v == 0 else 0))
        if not free.getbbox(): break
        grown = own.filter(ImageFilter.MaxFilter(3))
        take = ImageChops.multiply(free, grown.point(lambda v: 255 if v else 0))
        if not take.getbbox(): break
        own.paste(grown, mask=take)
    return own


def build(id_, groups):
    S_, ls, colored, comps, lb = A[id_]
    used = [tuple(k) for _, g in groups for k in g]
    missing = sorted(set(comps) - set(used)); extra = sorted(set(used) - set(comps)); dup = len(used) - len(set(used))
    full = _full(id_); size = full.size
    keys, own = owner_regions(id_)
    own = absorb_tails(own, full)
    def region(g):
        ids = {keys.index(tuple(k)) + 1 for k in g if tuple(k) in comps}
        return own.point([255 if v in ids else 0 for v in range(256)])
    regs = [region(g) for _, g in groups]
    leftover = own.point(lambda v: 0 if v else 255)
    unc = sum(1 for v in ImageChops.multiply(full, leftover).get_flattened_data() if v > 128)
    # vài điểm ảnh lẻ không thuộc nét nào: vẽ cùng bước cuối (chi tiết, trang trí) để không còn xám mãi
    regs[-1] = ImageChops.lighter(regs[-1], leftover)
    outs = []; acc = Image.new('L', size, 0); logo = ls[-1].crop(lb) if lb else None
    for r_ in regs:
        done = ImageChops.multiply(full, acc)
        new = ImageChops.multiply(full, r_).filter(ImageFilter.MaxFilter(3))
        o = Image.new('RGB', size, 'white'); o.paste(GRAY, mask=full); o.paste(BLACK, mask=done); o.paste(RED, mask=new)
        if logo: o.paste(logo, lb[:2])
        outs.append(o); acc = ImageChops.lighter(acc, r_)
    labels = [g[0] for g in groups]
    if colored: outs.append(S_[-1]); labels.append('Tô màu')
    else:
        o = Image.new('RGB', size, 'white'); o.paste(BLACK, mask=full)
        if logo: o.paste(logo, lb[:2])
        outs.append(o); labels.append('Hoàn thành')
    sheet(outs, labels, f'{OUTDIR}new_{id_}.png')
    print(id_, '| thiếu:', missing, '| thừa:', extra, '| trùng:', dup, '| điểm ảnh chưa thuộc bước nào:', unc)
    return outs, labels


def run(id_, spec):
    analyze_quiet(id_)
    apply_splits(id_, spec.get('splits'))
    if spec.get('uncovered'): add_uncovered(id_)
    return build(id_, spec['groups'])


def analyze_quiet(id_):
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()): analyze(id_)


def save_spec(id_, spec):
    json.dump(spec, open(os.path.join(SPECDIR, f'{id_}.json'), 'w'), ensure_ascii=False, indent=1)


def load_spec(id_):
    return json.load(open(os.path.join(SPECDIR, f'{id_}.json')))


def export(id_):
    outs, labels = run(id_, load_spec(id_))
    for f in os.listdir(HB + id_):
        if re.match(r'b\d\d\.jpg$', f): os.remove(HB + id_ + '/' + f)
    for i, o in enumerate(outs, 1):
        o.save(f'{HB}{id_}/b{i:02d}.jpg', quality=88, optimize=True, progressive=True)
    return labels
