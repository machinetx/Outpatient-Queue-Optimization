"""English 300 dpi decision figures, drawn from Phase 4 aggregates."""
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phase4.adapter import HERE,OUT

FIG = HERE/"figures"
NAVY,TEAL,ORANGE,RED,GRAY,BLUE = "#163450","#007F80","#D89026","#BD4B38","#526D83","#467EA3"


def page(num,title,sub,n=2,height=5.9):
    fig,axs = plt.subplots(1,n,figsize=(11.8,height),squeeze=False)
    fig.subplots_adjust(top=1-1.50/height,bottom=1.0/height,left=.135,right=.95,wspace=.27)
    fig.text(.045,1-.31/height,f"OPERATIONS PLANNING    /    PHASE 04      +      {num:02d}",
             size=9,weight="bold",color=TEAL)
    fig.text(.045,1-.72/height,title,color=NAVY,size=19,weight="bold")
    fig.text(.045,1-1.04/height,sub,size=10.2,color=GRAY)
    for ax in axs[0]:
        ax.set_axisbelow(True)
        ax.grid(axis="x",lw=.65,color="#DCE4EA")
    return fig,axs[0]


def save(fig,name,note):
    fig.text(.045,.28/fig.get_figheight(),note,size=9.3,color=GRAY)
    fig.savefig(FIG/(name+".png"),dpi=300,facecolor="white")
    plt.close(fig)


def bars(ax,labels,values,colors,title,limit=None,fmt="%.1f",show=True):
    y = np.arange(len(labels))
    boxes = ax.barh(y,values,color=colors,height=.57)
    ax.set(yticks=y,yticklabels=labels if show else [""]*len(labels))
    ax.invert_yaxis()
    ax.set_title(title,loc="left",fontsize=11,pad=9,weight="bold")
    ax.set_xlim(0,max(max(values),limit or 0)*1.21)
    if limit:
        ax.axvline(limit,color=RED,dashes=(4,3),lw=1.3,zorder=1)
    for b,v in zip(boxes,values):
        ax.annotate(fmt%v,(v,b.get_y()+b.get_height()/2),xytext=(4,0),textcoords="offset points",
                    va="center",color=NAVY,fontsize=9.4,bbox=dict(facecolor="white",edgecolor="none",pad=.4))


def draw():
    FIG.mkdir(exist_ok=True)
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":NAVY,
                         "axes.labelcolor":GRAY,"axes.titlecolor":NAVY,
                         **{"axes.spines."+s:False for s in ("top","bottom","left","right")},
                         "xtick.color":GRAY,"ytick.color":NAVY,"xtick.major.size":0,"ytick.major.size":0})
    x = pd.read_csv(OUT/"stress_summary.csv")
    ctrl = x.query("action=='A0' and scene!='S2'").set_index(["scene","plan"])
    labels = [scene+"   /   "+plan for scene,plan in ctrl.index]
    colors = [BLUE,GRAY,TEAL]*3
    fig,axes = page(1,"Frozen rosters under demand stress",
        "S0  Normal calendar          S1  Independent arrivals (+30%)          S3  Same visits, compressed morning arrivals",height=6.6)
    bars(axes[0],labels,ctrl.gt30*100,colors,"Total wait above 30 min (%)",10)
    bars(axes[1],labels,ctrl.p95,colors,"P95 total wait (min)",45,show=False)
    for ax in axes:
        for y in (2.5,5.5):
            ax.axhline(y,color="#CBD8E0",lw=.8)
    save(fig,"01_stress","Dashed lines mark service limits. All visits completed. B4 is the frozen 14-hour doctor roster.")
    fig,axes = page(2,"Day-ahead coverage and live dispatch",
            "B4 is the starting roster. A3 uses a full alternative roster before opening. A2 has a 30-minute minimum lead.")
    labels = ["A0   No change","A1   Morning","A2   Live","A3   B1","A3   B0"]
    for ax,s,title in zip(axes,["S1","S3"],["S1    /    More arrivals","S3    /    Earlier arrivals"]):
        z = x[x.scene==s].set_index(["plan","action"])
        rows = [z.loc[k] for k in [("B4","A0"),("B4","A1"),("B4","A2_30"),("B1","A0"),("B0","A0")]]
        bars(ax,labels,[100*r.gt30 for r in rows],[GRAY,TEAL,ORANGE,BLUE,NAVY],title+"    ·    Wait > 30 min (%)",10,
             show=s=="S1")
    save(fig,"02_response","The 10% line is one of two service limits. Only B0 passed both under S1. No tested response met both limits under S3.")
    fig,axes = page(3,"What response time costs",
            "B4 live dispatch   /   Two consecutive checks with 3+ waiting, or a longest doctor wait of at least 20 minutes.")
    for ax,metric,title,mult in zip(axes,["gt30","pre_doctor"],["Wait > 30 min (%)","Doctor queue before arrival (patient-min)"],[100,1]):
        ax.grid(False)
        ax.grid(axis="y",color="#DCE4EA")
        for scene,c,label in zip(["S0","S1","S3"],[TEAL,BLUE,ORANGE],["Normal","More arrivals","Earlier arrivals"]):
            block = x[x.scene==scene].set_index("action").loc[["A2_15","A2_30","A2_60"]]
            values = block[metric].to_numpy()*mult
            ax.plot([15,30,60],values,marker="o",lw=2.3,color=c,label=label)
            for k,v in zip([15,30,60],values):
                ax.annotate(f"{v:.1f}",(k,v),xytext=(0,7),textcoords="offset points",ha="center",fontsize=9)
        ax.set(xticks=[15,30,60],xlabel="Minimum call-in lead (min)",xlim=(9,66))
        ax.set_ylim(0,ax.get_ylim()[1]*1.12)
        ax.set_title(title,loc="left",fontsize=11,pad=9,weight="bold")
    axes[1].legend(loc="upper left",frameon=False,fontsize=9)
    save(fig,"03_lead_time","Right panel includes executed calls only. Start times round up to a half hour. The last legal four-hour start is 14:00.")
    fig,axes = page(4,"Absence risk and clearance authority",
            "B4   /   Missing doctors are unpaid. The comparison counts every unfinished visit as a service failure.",height=6.5)
    b = x.query("scene=='S2' and plan=='B4'").set_index(["absent","action"])
    rows = [b.loc[k] for k in [("D01","A0"),("D02","A0"),("D03","A0"),("D03","A2_30"),
                                 ("D03","Replace"),("D03","Guard")]]
    labels = ["D01   Missing","D02   Missing","D03   Missing","D03   Live","D03   Cover","D03   Guard"]
    colors = [BLUE,BLUE,RED,ORANGE,GRAY,TEAL]
    bars(axes[0],labels,[r.failure_rate*100 for r in rows],colors,"Wait > 30 min or unfinished (%)",10)
    bars(axes[1],labels,[r.unfinished_day for r in rows],colors,"Unfinished visits per day",fmt="%.2f",show=False)
    for ax in axes:
        ax.axhline(1.5,color="#CBD8E0")
    save(fig,"04_absence","D03 Cover works the scheduled shift. D03 Guard also holds clearance authority. Any unfinished visit fails the operational test.")


if __name__=="__main__":
    draw()
