"""Расчёт нормы, подбор блюд и граммов. Не зависит от сайта: можно использовать в любом приложении."""
import json
import math
from pathlib import Path

import numpy as np

DATA = json.loads((Path(__file__).parent / "data.json").read_text(encoding="utf-8"))
FOODS, RECIPES, MICRO = DATA["I"], DATA["R"], DATA["M"]
NUTRIENTS, SHARES, TYPES = DATA["NU"], DATA["SH"], DATA["TY"]

# Блюда, которые хорошо переносят заморозку
FREEZABLE = {r["id"] for r in RECIPES if any(x in r["n"] for x in (
    "Плов", "Тефтели", "баклажаном и рисом", "суп", "Нут со", "Фасоль с картофелем", "Чечевица с гриб", "Курица с гречкой", "Куриные шарики",
    "Запеканка", "Говядина в томате", "Капуста с курицей", "Чили с", "Перцы с", "Котлеты из", "Куриные котлеты", "Хашлама", "толма",
    "Дал из", "Карри из нута", "Борщ", "Гречаники", "Пастуший"))}
# Заготовки: 7 блюд (0-2 для холодильника, 3-6 для морозилки), пары на каждый день
GRID = [[0, 1], [2, 0], [1, 2], [3, 4], [5, 6], [3, 5], [4, 6]]
# Вид блюда: птица, рыба, красное мясо, печень, бобовые, остальное
KIND = {"chick": "b", "turk": "b", "salm": "f", "cod": "f", "tuna": "f", "shr": "f", "beef": "r", "liv": "l",
        "lent": "v", "chp": "v", "bean": "v", "tofu": "v", "hum": "v", "cfl": "v"}
BEANS = ("lent", "chp", "bean", "tofu", "hum", "cfl")
# Сколько обедов и ужинов каждого вида в неделю (минимум, максимум); BOX то же для блюд-заготовок
WEEK = {0: {"b": (5, 7), "f": (3, 4), "r": (2, 3), "l": (0, 1), "v": (0, 2), "e": (0, 1)},
        1: {"f": (7, 9), "v": (0, 6), "e": (0, 3)}}
BOX = {0: {"b": (3, 4), "f": (2, 2), "r": (2, 2), "l": (0, 0), "v": (0, 1), "e": (0, 1)},
       1: {"f": (3, 3), "v": (0, 4), "e": (0, 2)}}


def rnd(x):
    """Обычное округление: 0,5 вверх."""
    return math.floor(x + 0.5)


def test_score(s):
    """Баллы теста об отношениях с едой. 0, если тест пропущен."""
    return sum(int(x) for x in s["test"]) if all(int(x) for x in s["test"]) else 0


def is_gentle(s):
    return "ed" in s["health"] or test_score(s) >= 13


def is_stop(s):
    return "kid" in s["health"]


def macros(g):
    p = f = c = 0.0
    for k, v in g.items():
        x = FOODS[k]
        p += v * x[2] / 100
        f += v * x[3] / 100
        c += v * x[4] / 100
    return {"k": 4 * p + 9 * f + 4 * c, "p": p, "f": f, "c": c}


def nutrient(g, n):
    return sum(v * MICRO[k][NUTRIENTS[n][2]] / 100 for k, v in g.items() if k in MICRO)


# Норма в день: женщины, мужчины, беременность, кормление
NEED = DATA["NEED"]


def need(n, s):
    """Дневная норма нутриента: NIH, клетчатка по ВОЗ."""
    a, female = s["age"], s["sex"] != "m"
    preg, lact = "preg" in s["health"], "lact" in s["health"]
    i = 2 if preg else 3 if lact else 0 if female else 1
    if preg and lact:
        return max(NEED[n][2], NEED[n][3], 360 if n == "mg" and a > 30 else 0)
    if n == "fe" and i == 0 and a > 50:
        return 8
    if n == "ca" and i < 2 and ((female and a > 50) or a > 70):
        return 1200
    if n == "mg" and a > 30:
        return [320, 420, 360, 320][i]
    if n == "d" and a > 70:
        return 20
    return NEED[n][i]


# Формулы Национальных академий США (2023): константа, возраст, рост, вес
EER = {
    "f": {1.2: (584.9, 7.01, 5.72, 11.71), 1.375: (575.77, 7.01, 6.6, 12.14),
          1.55: (710.25, 7.01, 6.54, 12.34), 1.725: (511.83, 7.01, 9.07, 12.56)},
    "m": {1.2: (753.07, 10.83, 6.5, 14.1), 1.375: (581.47, 10.83, 8.3, 14.94),
          1.55: (1004.82, 10.83, 6.52, 15.91), 1.725: (-517.88, 10.83, 15.61, 19.11)},
}

WARN = {
    "low_goal": "Желаемый вес ниже здоровой нормы для этого роста (ИМТ меньше 18,5). Дефицит не применяю, меню рассчитано на поддержание веса.",
    "low_now": "Вес сейчас ниже здоровой нормы для этого роста. Меню рассчитано на поддержание, без дефицита. Стоит показаться врачу, чтобы понять причину.",
    "test": "По ответам видно, что еда сейчас вызывает напряжение, поэтому начинаем без дефицита: меню рассчитано на твой нынешний вес. Если переживаний станет больше, поговори с врачом или психологом.",
    "skip": "Тест об отношениях с едой пропущен, поэтому меню рассчитано на твой нынешний вес, без дефицита. Пройди его, это минута, и расчёт на похудение откроется.",
    "preg": "При беременности дефицит не применяем. Энергии может требоваться больше, это определит врач. Яйца, мясо и рыбу готовь полностью, молочное и брынзу бери только из пастеризованного молока.",
    "lact": "При кормлении грудью дефицит не применяем. Энергии обычно нужно больше, уточни у врача.",
    "diab": "При диабете менять рацион, особенно на инсулине или таблетках, нужно вместе с врачом. Меню рассчитано на поддержание веса и не является лечебной диетой.",
}


def target(s):
    """Личная норма: расход энергии по формуле 2023 года, нижний предел по Миффлину - Сан Жеору."""
    w, h, a, g = s["w"], s["h"], s["age"], s["goal"]
    bmr = 10 * w + 6.25 * h - 5 * a + (5 if s["sex"] == "m" else -161)
    e = EER[s["sex"]][s["act"]]
    tdee = e[0] - e[1] * a + e[2] * h + e[3] * w
    m2 = (h / 100) ** 2
    floor = 1500 if s["sex"] == "m" else 1200
    mode, warn, low, score = s["gt"] if s["gt"] in ("lose", "gain") else "keep", "", 0, test_score(s)
    if mode == "lose" and g / m2 < 18.5:
        mode, warn, low = "keep", WARN["low_goal"], math.ceil(18.5 * m2)
    if mode != "gain" and w / m2 < 18.5 and not warn:
        mode, warn = "keep", WARN["low_now"]
    if mode == "lose" and score >= 13:
        mode, warn = "keep", WARN["test"]
    own = [k for k in ("preg", "lact", "diab") if k in s["health"]]
    if own:
        mode, warn = "keep", "\n".join([WARN[k] for k in own] + ([WARN["low_now"]] if w / m2 < 18.5 else []))
    elif mode == "lose" and not score:
        mode, warn = "keep", WARN["skip"]
    pace = s["pace"]
    if mode == "lose":  # 12% удержали в CALERIE, 30% в рекомендациях AHA/ACC/TOS для лишнего веса, 22% среднее из 12, 25 и 30
        pace = min(pace, 0.12 if not score or w / m2 < 22 else 0.22 if w / m2 < 25 else 0.3)
    elif mode == "gain":
        pace = 0.1 if pace < 0.2 else 0.15 if pace < 0.3 else 0.2
    if mode == "lose":
        k = min(tdee, max(tdee * (1 - pace), tdee - 750, bmr, floor))
    elif mode == "gain":
        k = tdee * (1 + pace)
    else:
        k = tdee
    k = rnd(k / 10) * 10
    ref = 25 * m2 if w / m2 > 30 else w
    # Белок в граммах на кг и доля жиров: свои для женщин и мужчин, остальное углеводы
    man = s["sex"] == "m"
    p = rnd(min(ref * ((1.6 if mode == "keep" else 1.8) if man else (1.4 if mode == "keep" else 1.6)), k * 0.3 / 4))
    f = rnd(min(max(k * (.27 if man else .3 if mode == "lose" else .33) / 9, ref * (.8 if man or mode == "lose" else .9)), k * .35 / 9))
    c = rnd((k - 4 * p - 9 * f) / 4)
    weeks = 0 if mode == "keep" or abs(tdee - k) < 50 else abs(g - w) * 7700 / (abs(tdee - k) * 7)
    return {"k": k, "p": p, "f": f, "c": c, "bmr": bmr, "tdee": tdee, "mode": mode, "warn": warn, "low": low, "weeks": weeks}


SWEET = ("ban", "app", "ber", "ora", "kur", "coc")


def is_sweet(r):
    return any(k in r["i"] for k in SWEET)


def loves_sweet(kind, s):
    """Какие приёмы пищи делать сладкими: сладкоежке завтраки и перекусы, остальным только перекусы."""
    return s["taste"] == "sweet" and kind != "m" or s["taste"] == "mid" and kind == "s"


def allowed(r, s):
    """Подходит ли блюдо: время, тип питания, аллергии, нелюбимые продукты."""
    if is_sweet(r) and (s["taste"] == "none" or s["taste"] == "mid" and r["t"] == "b"):
        return False
    if "preg" in s["health"] and "liv" in r["i"] or s["time"] == "prep" and "liv" in r["i"]:
        return False
    if s["time"] == "prep":
        if r["t"] != "m" and r["m"] > 20:
            return False
    elif r["m"] > int(s["time"]):
        return False
    return all(FOODS[k][7] >= s["diet"] and FOODS[k][5] not in s["al"] and s["pref"].get(k) != -1 for k in r["i"])


def _steps(on, a, b, st):
    if not on:
        return [1.0]
    out, x = [], a
    while x <= b:
        out.append(x)
        x += st
    return out


def fit(r, t, s):
    """Если порция вышла заметно меньше нужной, увеличивает всё блюдо целиком, вместе с овощами."""
    a = _fit(r, t, s)
    k = macros(a)["k"]
    if k >= t["k"] * .93:
        return a
    u = min(1.6, t["k"] / k)
    b = _fit({"i": {x: v if x == "oil" else v * u for x, v in r["i"].items()}}, t, s)
    return b if abs(macros(b)["k"] - t["k"]) < abs(k - t["k"]) else a


def _fit(r, t, s):
    """Подбирает граммы так, чтобы блюдо попало в нужные калории, белки, жиры и углеводы."""
    z = max(1, t["k"] / 550)
    roles = [FOODS[k][6] for k in r["i"]]
    A, B, D = np.meshgrid(_steps("p" in roles, .5, 2.2 * z, .1), _steps("c" in roles, .4, 2.6 * z, .1),
                          _steps("f" in roles, .4, 1.8 * z, .2), indexing="ij")
    scale = {"p": A, "c": B, "f": D, "v": np.ones_like(A)}
    p, f, c, grams = np.zeros_like(A), np.zeros_like(A), np.zeros_like(A), {}
    for k, base in r["i"].items():
        x, g = FOODS[k], base * scale[FOODS[k][6]]
        if k == "egg":
            v = np.maximum(1, np.floor(g / 55 + .5)) * 55
        elif k == "oil":
            v = np.maximum(2, np.floor(g + .5))
            if s["oil"] == "0":
                v = np.minimum(v, 5)
        else:
            v = np.maximum(5, np.floor(g / 5 + .5) * 5)
        grams[k] = v
        p, f, c = p + v * x[2] / 100, f + v * x[3] / 100, c + v * x[4] / 100
    kc = 4 * p + 9 * f + 4 * c
    err = (8 * ((kc - t["k"]) / t["k"]) ** 2 + 2 * ((p - t["p"]) / t["p"]) ** 2
           + ((f - t["f"]) / t["f"]) ** 2 + .7 * ((c - t["c"]) / t["c"]) ** 2)
    i = np.unravel_index(np.argmin(err), err.shape)
    return {k: int(v[i]) for k, v in grams.items()}


def _protein(r):
    return next((k for k in r["i"] if FOODS[k][6] == "p"), None)


def _kind(r):
    return KIND.get(_protein(r), "e")


def _grain(r):
    return next((k for k in r["i"] if FOODS[k][6] == "c"), None)


def _meal(r, cand, pos=None, g=None):
    return {"r": r["id"], "cand": [x["id"] for x in cand], "pos": pos, "g": g, "v": macros(g) if g else None}


# Недельный бюджет на человека: верхняя граница
CAP = {"Армения": (20000, 30000), "Россия": (5000, 7000), "Грузия": (145, 215), "США": (55, 80)}


def price(g, country):
    p = DATA["PR"][country]["p"]
    return sum(p[k] * (v / 55 if k == "egg" else v / 920 if k == "oil" else v / 1000) for k, v in g.items())


def spent(week, country):
    return sum(price(m["g"], country) for d in week for m in d if m)


def plan(s):
    """Меню на 7 дней. Если выходит дороже бюджета, подбирает блюда дешевле."""
    best, tier = build(s, 0, 1), {"b1": 0, "b2": 1}.get(s["bud"])
    if tier is None or s["country"] not in CAP:
        return best
    cap, low = CAP[s["country"]][tier], spent(best["week"], s["country"])
    for w in (3, 8, 20, 50):
        if low <= cap:
            break
        x = build(s, w, cap)
        c = spent(x["week"], s["country"])
        if c < low:
            low, best = c, x
    return best


def build(s, lam, cap):
    prep, t, n = s["time"] == "prep", target(s), str(s["meals"])
    types, shares, used, week = TYPES[n], SHARES[n], {}, []

    def likes(r):
        m = macros(r["i"])["k"]
        score = 0
        for x in NUTRIENTS:
            v = nutrient(r["i"], x) / m * t["k"] / need(x, s)
            if x == "fib":  # до нормы плюс, сильно выше нормы минус
                score += min(1, v) * 2 - max(0, v - 1.4) * 3
            else:
                score += min(1.5, v) * (4 if x in s["nu"] else 2 if x == "ca" else .5)
        return 3 * sum(s["pref"].get(k) == 1 for k in r["i"]) + score - (
            lam * price(r["i"], s["country"]) / m * t["k"] * 7 / cap if lam else 0)

    cnt, beans, shift = {}, 0, s["wk"] * 4

    def old(i):  # блюда прошлой и позапрошлой недели берём в последнюю очередь
        return sum(p for ids, p in zip(s["hist"], (150, 70)) if i in ids)

    free = any(s["pref"].get(k) == 1 for k in BEANS)  # бобовые отмечены «хочу чаще»: не ограничиваем
    bean_max = {0: 3, 1: 5, 2: 8}.get(s["diet"], 99)

    def quota(r, limits):
        k = _kind(r)
        q = limits.get(s["diet"], {}).get(k)
        if not q or (k == "v" and free):
            return 0
        n = cnt.get(k, 0)
        return -300 if n >= q[1] else 25 if n < q[0] else 0

    def too_many_beans(r):
        return -200 if any(k in r["i"] for k in BEANS) and not free and beans >= bean_max else 0

    pool = {x: [r for r in RECIPES if r["t"] == x and allowed(r, s)] for x in "bms"}
    for x in "bs":
        nice = [r for r in pool[x] if is_sweet(r)] if loves_sweet(x, s) else []
        if len(nice) > 6:
            pool[x] = nice
    by_id = {r["id"]: r for r in RECIPES}
    box, portions = [None] * 7, {}
    if prep:
        frozen = [r for r in pool["m"] if r["id"] in FREEZABLE]
        share = sum(q for x, q in zip(types, shares) if x == "m") / 2
        for q in (3, 4, 5, 6, 0, 1, 2):
            cand = frozen if q > 2 and frozen else pool["m"]
            r = by_id.get(s["ov"].get(f"p{q}"))
            if r not in cand:
                done = [by_id[b["r"]] for b in box if b]
                r = max(cand, key=lambda x: likes(x) - 600 * sum(y is x for y in done)
                        - 4 * sum(_protein(y) == _protein(x) for y in done)
                        - 4 * sum(_grain(y) == _grain(x) for y in done) + quota(x, BOX) - old(x["id"]) + (x["id"] * 7 + q * 3 + shift) % 11 / 5, default=None)
            if r:
                if r["id"] not in portions:
                    portions[r["id"]] = fit(r, {x: t[x] * share for x in "kpfc"}, s)
                box[q] = _meal(r, cand, q, portions[r["id"]])
                cnt[_kind(r)] = cnt.get(_kind(r), 0) + 1
    for d in range(7):
        day, mi = [], 0
        for i, x in enumerate(types):
            if prep and x == "m":
                day.append(dict(box[GRID[d][mi]]) if box[GRID[d][mi]] else None)
                mi += 1
                continue
            cand, r = pool[x], by_id.get(s["ov"].get(f"{d}-{i}"))
            if r not in cand:
                today = [(types[j], by_id[m["r"]]) for j, m in enumerate(day) if m]
                before = {m["r"] for m in week[d - 1] if m} if d else set()
                near = [b for _, b in today] + ([by_id[m["r"]] for m in week[d - 1] if m] if d else [])
                r = max(cand, key=lambda y: likes(y) - used.get(y["id"], 0) * 400 - (200 if y["id"] in before else 0)
                        - (900 if any(b is y for _, b in today) else 0)
                        - (30 if any(b["t"] == x and _kind(b) == _kind(y) for _, b in today) else 0)
                        - 4 * sum(_grain(b) == _grain(y) for b in near)
                        + (quota(y, WEEK) if x == "m" else 0) + too_many_beans(y)
                        + (250 if loves_sweet(x, s) and is_sweet(y) else 0)
                        - (60 if "liv" in y["i"] and used.get(y["id"]) else 0) - old(y["id"]) + (y["id"] * 7 + d * 5 + i * 3 + shift) % 11 / 5, default=None)
            if r:
                used[r["id"]] = used.get(r["id"], 0) + 1
                beans += any(k in r["i"] for k in BEANS)
                if x == "m":
                    cnt[_kind(r)] = cnt.get(_kind(r), 0) + 1
            day.append(_meal(r, cand) if r else None)
        rest, left = {x: t[x] for x in "kpfc"}, 1.0
        fixed = [bool(m and m["g"]) for m in day]
        for i, m in enumerate(day):
            if fixed[i]:
                rest = {x: rest[x] - m["v"][x] for x in rest}
                left -= shares[i]
        for i, m in enumerate(day):
            if fixed[i]:
                continue
            if m:
                z = min(1, shares[i] / left)
                need_ = {x: max(rest[x] * z, 80 if x == "k" else 3) for x in rest}
                for x in "pfc":
                    need_[x] = max(need_[x], .5 * t[x] * need_["k"] / t["k"])
                m["g"] = fit(by_id[m["r"]], need_, s)
                m["v"] = macros(m["g"])
                rest = {x: rest[x] - m["v"][x] for x in rest}
            left -= shares[i]
        # день всё ещё недобирает: увеличиваем приём, которому не хватает сильнее всего, сохраняя состав блюда
        seen = set()
        while True:
            lack = t["k"] - sum(m["v"]["k"] for m in day if m)
            free_ = [i for i, m in enumerate(day) if m and not fixed[i] and i not in seen]
            if lack < t["k"] * .05 or not free_:
                break
            j = max(free_, key=lambda i: shares[i] * t["k"] - day[i]["v"]["k"])
            seen.add(j)
            m = day[j]
            rec = by_id[m["r"]]
            base = macros(rec["i"])
            u = (m["v"]["k"] + lack) / base["k"]
            g = fit(rec, {x: base[x] * u for x in "kpfc"}, s)
            v = macros(g)
            if m["v"]["k"] < v["k"] <= m["v"]["k"] + lack * 1.3:
                m["g"], m["v"] = g, v
        week.append(day)
    return {"T": t, "week": week}


def clean(raw):
    """Проверяет данные анкеты. При ошибке бросает ValueError."""
    def num(k, lo, hi):
        v = float(raw[k])
        if not lo <= v <= hi:
            raise ValueError(f"{k}: допустимо от {lo} до {hi}")
        return v

    def one(k, options):
        v = str(raw[k])
        if v not in options:
            raise ValueError(f"{k}: неизвестное значение")
        return v

    try:
        s = {"sex": one("sex", "fm"), "age": num("age", 18, 90), "h": num("h", 129, 221), "w": num("w", 34, 251),
             "act": float(one("act", ("1.2", "1.375", "1.55", "1.725"))), "pace": num("pace", .1, .3), "gt": one("gt", ("lose", "keep", "gain", "bet")),
             "health": [x for x in (raw["health"] if isinstance(raw["health"], list) else [raw["health"]]) if x in ("no", "preg", "lact", "diab", "kid", "ed")], "meals": one("meals", "345"),
             "diet": int(one("diet", "0123")), "time": one("time", ("99", "30", "prep")), "oil": one("oil", "01"),
             "wk": max(0, min(99999, int(raw.get("wk") or 0))),
             "hist": [[int(x) for x in h[:60]] for h in (raw.get("hist") or [])[:2]],
             "taste": raw.get("taste") if raw.get("taste") in ("sweet", "mid", "none") else "",
             "country": str(raw.get("country", "")), "bud": str(raw.get("bud", "")),
             "nu": [x for x in raw["nu"] if x in NUTRIENTS and x != "fib"], "al": [x for x in raw["al"] if x in DATA["AL"]],
             "pref": {k: int(v) for k, v in raw["pref"].items() if k in FOODS}, "ov": {str(k): int(v) for k, v in raw["ov"].items()},
             "test": [min(5, max(0, int(x))) for x in raw["test"]][:6]}
        s["goal"] = num("goal", 34, 251) if s["gt"] in ("lose", "gain") else s["w"]
        if len(s["test"]) != 6:
            raise ValueError("test: нужно 6 ответов")
        return s
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"Не хватает данных: {e}") from e
