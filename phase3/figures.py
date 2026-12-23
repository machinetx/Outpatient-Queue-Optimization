"""Five report figures. Read aggregate or staff-level Phase 3 exports only."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd
from phase3.shifts import HERE,CFG,ROLES

NAVY,TEAL,GOLD,RED,GRAY = "#163450","#007F80","#E5A538","#BD4B38","#516C83"
PALETTE = ["#447CA6",TEAL,"#263E65"]
FIG = HERE/"figures"
OUT = HERE/"results"


def read(name):
    return pd.read_csv(OUT/(name+".csv"))


def page(i,title,note,rows=1,cols=1,height=6.1):
    fig,axes = plt.subplots(rows,cols,figsize=(11,height),squeeze=False)
    fig.subplots_adjust(top=1-1.22/height,left=.115,right=.955,bottom=.83/height,hspace=.57,wspace=.26)
    fig.text(.045,1-.32/height,f"OPERATIONS PLANNING    /    PHASE 03      +      {i:02d}",color=TEAL,
             fontsize=9,weight="bold")
    fig.text(.045,1-.76/height,title,color=NAVY,fontsize=20,weight="bold")
    fig.text(.045,.23/height,note,color=GRAY,fontsize=9.2)
    for ax in axes.ravel():
        ax.grid(axis="y",color="#DFE6EB",linewidth=.65)
        ax.set_axisbelow(True)
    return fig,axes.ravel()


def save(fig,name):
    fig.savefig(FIG/(name+".png"),dpi=300,facecolor="white")
    plt.close(fig)


def hour(x):
    h,m = x.split(":")
    return int(h)+int(m)/60


def draw():
    FIG.mkdir(exist_ok=True)
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":NAVY,
        "axes.labelcolor":GRAY,"axes.titleweight":"bold","axes.spines.top":False,
        "axes.spines.right":False,"axes.spines.left":False,"axes.spines.bottom":False,
        "xtick.color":GRAY,"ytick.color":GRAY,"xtick.major.size":0,"ytick.major.size":0})
    shifts = read("selected_roster").query("label=='Recommended'")
    data = read("baseline_comparison").set_index("label")
    coverage = read("coverage").query("label=='Recommended'")
    work = read("workload")
    fig,(ax,) = page(1,"Optimized Employee Shift Gantt Chart",
        "Striped blocks show unpaid breaks.   *  Authorized for clearance after 18:00.   All times are scheduled local times.")
    names = []
    for y,row in enumerate(shifts.itertuples()):
        a,b = hour(row.start_time),hour(row.end_time)
        color = PALETTE[ROLES.index(row.role)]
        names.append(row.employee+(" *" if row.clears else ""))
        ax.barh(y,b-a,left=a,height=.58,color=color)
        if pd.notna(row.break_start):
            c,d = hour(row.break_start),hour(row.break_end)
            ax.barh(y,d-c,left=c,height=.58,color="#FFE7AE",hatch="////",edgecolor=GOLD)
        ax.text(a+.10,y,row.start_time,va="center",color="white",fontsize=9)
        ax.text(b-.10,y,row.end_time,va="center",ha="right",color="white",fontsize=9)
    ax.set(yticks=np.arange(len(names)),yticklabels=names,xticks=range(8,19),xlim=(8,18))
    ax.set_xticklabels([f"{h:02}:00" for h in range(8,19)])
    ax.invert_yaxis()
    ax.grid(axis="x",color="#D6E0E8")
    ax.legend(handles=[Patch(color=c,label=r.title()) for r,c in zip(ROLES,PALETTE)]+
              [Patch(color=GOLD,label="Break")],ncol=4,loc="lower left",bbox_to_anchor=(0,1),frameon=False)
    save(fig,"01_shift_gantt")
    fig,axes = page(2,"Time-Varying Demand and Staffing",
        "Work per 30 min divided by 30. Pre-opening and late arrivals enter the edge bins. Steps exclude scheduled breaks.",3,1,7.5)
    x = np.arange(8,18,.5)
    for j,(r,ax) in enumerate(zip(ROLES,axes)):
        rows = coverage[coverage.role==r]
        dev = work[work.role==r]
        ax.bar(x+.25,dev.work/30,width=.44,color="#BDCFDF",label="Initial load · development")
        ax.plot(x+.25,rows.released_work/30,color=RED,marker=".",label="Released load · validation")
        ax.stairs(rows.staff.to_numpy(),np.arange(8,18.1,.5),color=PALETTE[j],lw=2.4,
                  baseline=None,label="Planned staff")
        ax.set(xlim=(8,18),xticks=range(8,19),ylim=(0,max(rows.staff.max()+.35,1.4)))
        ax.set_title(r.title(),loc="left",fontsize=11)
        if not j:
            ax.legend(ncol=3,loc="lower right",bbox_to_anchor=(1,1),frameon=False,fontsize=9)
    save(fig,"02_demand_staff")

    history = read("iteration_history").query("branch=='Joint'")
    fig,axes = page(3,"Simulation Optimization Iterations",
        "Development panel   /   Accepted rosters only.  Each point uses the same patient inputs.  Dashed lines mark the two service limits.",1,3,5.2)
    for ax,k,mult,title,limit in zip(axes,["cost","sla","p95"],[1,100,1],
             ["Labor cost per day","Wait > 30 min (%)","P95 wait (min)"],[0,100*CFG["sla"],CFG["p95_limit"]]):
        y = history[k]*mult
        x = history.iteration
        ax.plot(x,y,color=TEAL,lw=2.7,marker="o",ms=7)
        if limit:
            ax.axhline(limit,color=RED,ls="--",lw=1.5)
        for i,v in zip(x,y):
            ax.annotate(f"{v:.2f}",(i,v),xytext=(0,10),textcoords="offset points",ha="center",fontsize=9)
        ax.set_title(title,fontsize=11,pad=12)
        ax.set(xticks=x,xlabel="Iteration",ylim=(0 if limit else min(y)*.88,max(limit,max(y))*1.13),
               xlim=(x.min()-.45,x.max()+.45))
    save(fig,"03_iterations")

    fig,axes = page(4,"Baseline vs Optimized Staffing",
          "Independent validation   /   Legal employee shifts.  Bars show point estimates.  The dashed line marks the 10% limit.",2,2,7.3)
    labels = ["B0","B1","B2","B3","B4"]
    for ax,k,mult,title in zip(axes,["doc_hours","cost","mean","sla"],[1,1,1,100],
             ["Scheduled doctor hours","Labor cost per day","Mean total wait (min)","Wait > 30 min (%)"]):
        y = data.loc[labels,k].to_numpy()*mult
        bars = ax.bar(labels,y,color=[*["#6C899F"]*4,TEAL],width=.63)
        for bar,v in zip(bars,y):
            inside = k=="sla" and v>8
            ax.annotate(f"{v:.2f}",(bar.get_x()+bar.get_width()/2,v),ha="center",
                        xytext=(0,-14 if inside else 4),textcoords="offset points",
                        color="white" if inside else NAVY,fontsize=9.5)
        ax.set_title(title,loc="left",fontsize=11)
        ax.set_ylim(0,max(max(y),10 if k=="sla" else 0)*1.25)
        if k=="sla":
            ax.axhline(10,color=RED,lw=1.2,ls="--")
    save(fig,"04_comparison")

    pts = read("pareto_frontier")
    fig,(ax,) = page(5,"Cost-Service Pareto Frontier",
        "Development panel   /   Efficiency uses cost, mean wait, P95 and violation rate.  Line shows the 2D cost–mean envelope only.")
    ranked = pts.sort_values(["cost","mean"])
    line = ranked[ranked["mean"]<ranked["mean"].cummin().shift(1,fill_value=np.inf)]
    ax.plot(line.cost,line["mean"],color=TEAL,lw=1.1,zorder=1)
    for mask,c,label in [(~pts.frontier,"#B5C6D5","Dominated"),(pts.frontier,TEAL,"Four-metric frontier")]:
        rows = pts[mask]
        ax.scatter(rows.cost,rows["mean"],s=34,c=c,label=label,edgecolor="white",lw=.55,zorder=2)
    subset = data.loc[["R0","B0","B1","B2","B3","B4","Recommended"]]
    for sid,group in subset.groupby("id"):
        row = pts[pts.id==sid].iloc[0]
        key = group.index[0]
        text = " / ".join(n for n in group.index if n!="Recommended") or "Selected"
        a,b = {"R0":(-14,-20),"B0":(33,9),"B1":(22,30),"B2":(22,24),
               "B3":(-15,-23),"B4":(18,18)}.get(key,(22,28))
        if "Recommended" in group.index:
            ax.scatter(row.cost,row["mean"],marker="*",s=210,c=GOLD,edgecolor=NAVY,zorder=4)
        ax.annotate(text,(row.cost,row["mean"]),xytext=(a,b),textcoords="offset points",
                    fontsize=9,color=NAVY,bbox=dict(facecolor="white",alpha=.90,edgecolor="none",pad=1),
                    arrowprops=dict(arrowstyle="-",color=GRAY,lw=.8))
    handles,labels = ax.get_legend_handles_labels()
    ax.legend(handles+[Line2D([],[],marker="*",markersize=14,color=GOLD,ls="")],
              labels+["Recommended"],loc="upper right",frameon=False)
    ax.set(xlabel="Expected labor cost per day (relative units)",ylabel="Mean total wait (minutes)",
           ylim=(0,pts["mean"].max()*1.10))
    save(fig,"05_pareto")
