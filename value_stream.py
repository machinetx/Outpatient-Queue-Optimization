"""Render the English value stream figure from approved aggregate means only."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import FancyBboxPatch
import pandas as pd


def draw():
    """Plot station waiting, service and intervening transfer time on separate scales."""
    root = Path(__file__).resolve().parent
    df = pd.read_csv(root/"results/calibration/flow.csv")
    stats = df[df["sample"]=="B"].set_index("metric")["mean"]
    ink,muted,teal,amber,blue = "#163450","#516C83","#007F80","#B15526","#467EA3"
    fig = plt.figure(figsize=(12,6.45))
    ax = fig.add_axes([0,0,1,1])
    ax.set(xlim=(0,1),ylim=(0,1))
    ax.axis("off")

    def text(x,y,label,size=11,c=ink,bold=False,ha="left"):
        ax.text(x,y,label,color=c,fontsize=size,ha=ha,va="center",
                fontweight="bold" if bold else "normal")

    text(.045,.936,"OPERATIONS PLANNING    /    PHASE 01      +      OBSERVED SAMPLE",10,teal,True)
    text(.045,.856,"Where time goes in an outpatient visit",22,ink,True)
    text(.045,.786,"RFID sample B    /    473 visits across 29 collection dates    /    Mean lead time %.2f minutes"%stats.total,12,muted)
    for j,(role,label) in enumerate([("registration","Registration"),("vitals","Vitals"),("doctor","Physician")]):
        x=.045+j*.343
        w=stats[role+"_wait"]
        s=stats[role+"_service"]
        ax.add_patch(FancyBboxPatch((x,.354),.224,.343,boxstyle="round,pad=.006,rounding_size=.012",
                                    edgecolor="#D4E0E7",facecolor="#F3F7FA"))
        text(x+.016,.64,label,15,ink,True)
        for y,key,value,c in [(.567,"Waiting",w,amber),(.495,"Service",s,teal)]:
            text(x+.016,y,key,11.5,c)
            text(x+.205,y,f"{value:.2f} min",11.5,c,True,"right")
        text(x+.016,.402,f"Waiting share    {w/(w+s):.1%}",10.5,muted)
        if j<2:
            m=x+.2835
            duration=stats[["registration_to_vitals","vitals_to_doctor"][j]]
            text(m,.584,"Transfer",10.5,blue,True,"center")
            ax.annotate("",(m+.045,.528),(m-.045,.528),arrowprops=dict(arrowstyle="->",lw=1.7,color=blue))
            text(m,.47,f"{duration:.2f} min",10,blue,False,"center")
    text(.045,.264,"Mean time per visit",11,ink,True)
    x=.045
    for key,label,color in [("wait_sum","Waiting",amber),("service_sum","Service",teal),("transfer_sum","Transfer",blue)]:
        v=stats[key]
        width=.91*v/stats.total
        ax.barh(.175,width,height=.104,left=x,color=color)
        text(x+width/2,.175,f"{label}  {v:.2f}",10,"white",True,"center")
        x+=width
    text(.045,.054,"Stage share = mean waiting / (mean waiting + mean service). Transfer intervals may include delays between stations.",10,muted)
    fig.savefig(root/"figures/01_value_stream.png",dpi=300,facecolor="white")
    plt.close(fig)


if __name__=="__main__":
    draw()
