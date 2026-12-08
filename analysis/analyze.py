from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt


FOLDER = Path(__file__).resolve().parent
REPEATS = 5000
ALPHA = 0.05

raw = pd.read_json(FOLDER / "flights-2k.json")
data = raw[["date", "origin", "destination", "distance", "delay"]].copy()
data["date"] = pd.to_datetime(data["date"], format="%Y/%m/%d %H:%M", errors="coerce")
for column in ["distance", "delay"]:
    data[column] = pd.to_numeric(data[column], errors="coerce")
data = data.dropna().drop_duplicates()
data = data[data["distance"] > 0].copy()
data.to_csv(FOLDER / "flights_clean.csv", index=False, encoding="utf-8-sig")

# H0: расстояние и задержка не связаны. Меряем линейную связь по Пирсону.
distance = data["distance"]
delay = data["delay"]
correlation = distance.corr(delay)

# Перемешиваем задержки и считаем, как часто |r| не меньше исходного.
rng = np.random.default_rng(22)
extreme = 0
for _ in range(REPEATS):
    shuffled = pd.Series(rng.permutation(delay), index=distance.index)
    if abs(distance.corr(shuffled)) >= abs(correlation):
        extreme += 1
p_value = (extreme + 1) / (REPEATS + 1)

fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
ax.scatter(distance, delay, color="#245a81", alpha=0.28, s=12, edgecolors="none")
ax.axhline(0, color="#777777", linewidth=1)
ax.set(
    title="Расстояние и задержка рейса",
    xlabel="Расстояние, мили",
    ylabel="Задержка, минуты",
)
ax.grid(alpha=0.18)
fig.savefig(FOLDER / "flights_scatter.png", dpi=180)
plt.close(fig)

decision = "отвергаем H0" if p_value < ALPHA else "нет оснований отвергать H0"
result = (
    f"Строк в источнике — {len(raw)}\n"
    f"Строк после очистки — {len(data)}\n"
    f"Средняя задержка — {delay.mean():.2f} мин\n"
    f"Коэффициент Пирсона r = {correlation:.4f}\n"
    f"Перестановочный тест, {REPEATS} повторов, p = {p_value:.4f}\n"
    f"При уровне значимости {ALPHA} {decision}.\n"
)
print(result)
(FOLDER / "results.txt").write_text(result, encoding="utf-8-sig")
