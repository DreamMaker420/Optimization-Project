"""Draw the two planting calendars and diagnostic figures from retained CSVs."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from crop_data import HERE, load_data


def setup():
    for font in ("Microsoft YaHei", "Noto Sans CJK SC", "SimHei"):
        if any(f.name == font for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = font
            break
    plt.rcParams.update({"axes.unicode_minus": False, "axes.spines.top":False,
                         "axes.spines.right":False, "svg.fonttype":"path"})


def save(fig, folder, name):
    for fmt in ("png", "svg"):
        fig.savefig(folder / f"{name}.{fmt}", dpi=230, bbox_inches="tight", pad_inches=.05)
    plt.close(fig)


def calendar(d, path, folder, name):
    frame = pd.read_csv(path / "plan.csv")
    choices = frame.iloc[:, 2:].to_numpy(int)
    # Category plus text gives a readable figure in grayscale.
    group = np.where(choices == 0, 0, np.where(choices <= 5, 1, 2))
    fig, ax = plt.subplots(figsize=(8.5, 8.4))
    colors = ["#eeeeee", "#b8dccc", "#f6e6c6"]
    ax.imshow(group, cmap=ListedColormap(colors), vmin=0, vmax=2, aspect="auto")
    for (i, j), crop in np.ndenumerate(choices):
        ax.text(j, i, d.names[crop], ha="center", va="center", fontsize=8.9,
                color="#153d32" if group[i,j] == 1 else "#382f22", weight="bold" if group[i,j] == 1 else "normal")
    ax.set_xticks(range(8), ["2023\n实绩"] + [str(y) for y in range(2024,2031)])
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(frame)), [f"{p}   {a:g}亩" for p,a in zip(d.plots,d.area)], fontsize=8)
    ax.set_xticks(np.arange(-.5, 8), minor=True)
    ax.set_yticks(np.arange(-.5, len(frame)), minor=True)
    ax.grid(which="minor", color="white", linewidth=1)
    ax.tick_params(which="both", length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.axvline(.5, color="#3b5360", linewidth=1.6)
    for boundary in (5.5, 19.5):
        ax.axhline(boundary, color="#67777d", linewidth=1.2)
    ax.legend(handles=[Patch(color=c,label=lab) for c,lab in zip(colors,["休耕","豆类","其他作物"])],
              loc="upper center", bbox_to_anchor=(.5,-.008), ncol=3, frameon=False, fontsize=9)
    fig.tight_layout()
    save(fig, folder, name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=HERE/"results", help="experiment results directory")
    out = ap.parse_args().out
    folder = out/"figures"
    folder.mkdir(exist_ok=True)
    setup()
    d = load_data()
    result = pd.read_csv(out/"summary.csv")
    for alpha, name in [(0,"rotation_waste"),(.5,"rotation_discount")]:
        runs = result[(result.years==7) & (result.alpha==alpha) & result.cap.isna() & result.feasible]
        best_run = runs.loc[runs.profit_yuan.idxmax(), "run"]
        calendar(d, out/best_run, folder, name)
    fig, axes = plt.subplots(1, 2, figsize=(9.2,3.5), sharey=False, layout="constrained")
    for ax, alpha, title in zip(axes, [0,.5], ["超产滞销", "超产半价出售"]):
        for seed, color in zip([11,29,47],["#14665a","#ba6b2e","#596a9b"]):
            trace = pd.read_csv(out/f"y7_a{alpha:g}_mfree_sa_{seed}"/"trace.csv")
            ax.plot(trace.step/10000, trace.best_yuan/10000, color=color, label=f"种子 {seed}", lw=1.6)
        ax.set(xlabel="候选修改次数（万次）", title=title)
        ax.set_ylabel("历史最好利润（万元）")
        ax.grid(axis="y", alpha=.22)
        ax.legend(frameon=False, fontsize=8)
    save(fig, folder, "search")
    fig, axes = plt.subplots(1,2,figsize=(9.2,3.8),layout="constrained")
    for ax, alpha, title in zip(axes,[0,.5],["超产滞销","超产半价出售"]):
        rows = result[(result.method=="milp") & (result.years==7) & (result.alpha==alpha)].copy()
        rows["sort"] = rows.cap.fillna(26)
        rows = rows.sort_values("sort")
        x = np.arange(len(rows))
        a, b = rows.profit_yuan.to_numpy()/10000, rows.upper_yuan.to_numpy()/10000
        ax.vlines(x,a,b,color="#8daba5",lw=4)
        ax.scatter(x,a,c="#145e50",label="已得可行利润",s=35,zorder=3)
        ax.scatter(x,b,c="#b05a2d",marker="_",s=140,label="求解器上界",zorder=3)
        ax.set(xlim=(-.45,2.45),xticks=x,xticklabels=["2 块","3 块","无上限"],
               xlabel="每种作物每年的地块数上限",ylabel="七年利润（万元）",title=title)
        ax.grid(axis="y",alpha=.22)
        ax.legend(frameon=False,fontsize=8)
    save(fig,folder,"cap_bounds")


if __name__ == "__main__":
    main()

