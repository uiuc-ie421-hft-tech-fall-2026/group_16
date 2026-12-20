"""Typeset the exploratory supplement with ReportLab. Run from the trusted project root."""
from argparse import ArgumentParser
import json
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit

root=Path("reports/timing-review")
def read(f):
    return json.loads((root/f).read_text())
m,d,w,wd,s,a=map(read,["missing.json","missing-days.json","width.json","width-days.json","spread.json","anchor.json"])
assert m['first_nonpositive_pct'][60]==95 and m['first_lower_includes_zero_pct'][60]==80
assert w['comparisons']['250_all']['independent']['min_gap_ms']==294.248
assert d['baseline_restriction']['shocks']==8952 and a['pairs']['quote_first_first_qualifying']==1407
assert s['comparisons']['250_all']['independent']['min_gap_ms']==282.297
quoted=read('../btc-lead-lag/evidence/review.json')['quoted']['autumn']['at_0_ms']
assert quoted['shocks']==9546 and round(quoted['worst_pp'][0],2)==31.97
assert d['baseline_restriction']['no_eligible_control']==594
assert round(d['baseline_restriction']['worst_pp'][0],2)==32.39
assert a['monitor']['no_warning_through_window']==114 and a['monitor']['caught'][2]==114
parser=ArgumentParser(description=__doc__)
parser.add_argument('--fonts',type=Path,help='Directory containing DejaVu Sans, Bold and Mono TTF files')
fonts=parser.parse_args().fonts
if fonts is None:
    fonts=next(Path('.venv/lib').glob('python*/site-packages/matplotlib/mpl-data/fonts/ttf'),None)
if fonts is None:
    try:
        from matplotlib import get_data_path
    except ImportError:
        parser.error('Use --fonts to point to the DejaVu font directory')
    fonts=Path(get_data_path())/'fonts'/'ttf'
for alias,fn in [('regular','DejaVuSans'),('bold','DejaVuSans-Bold'),('mono','DejaVuSansMono')]:
    pdfmetrics.registerFont(TTFont(alias,str(fonts/(fn+'.ttf'))))
out=root/'timing-review.pdf'
c=Canvas(str(out),pagesize=(612,792),invariant=1)
c.setTitle("Signal & Delay | When can we trust the timing?")
c.setAuthor("IE 421 · Signal & Delay research supplement")
ink='#131E2B';sub='#435367';green='#006B5B';orange='#AB441F';blue='#315FAB';rule='#D7DFE5';light='#F1F5F7'
def box(x,y,width,height,color):
    c.setFillColor(HexColor(color)); c.rect(x,792-y-height,width,height,stroke=0,fill=1)
def text(x,y,msg,size=10,font='regular',color=ink,align='left'):
    msg=str(msg)
    length=pdfmetrics.stringWidth(msg,font,size)
    x-=length if align=='right' else length/2 if align=='center' else 0
    if x<14 or x+length>598 or y>776: raise ValueError((x,y,length,msg))
    c.setFillColor(HexColor(color)); c.setFont(font,size); c.drawString(x,792-y,msg)
def para(y,words,x=42,width=528,size=10.3,step=15,color=sub,limit=736):
    for line in simpleSplit(words,'regular',size,width):
        if y>limit: raise ValueError((y,limit,line))
        text(x,y,line,size,color=color); y+=step
    return y
def subhead(y,t):
    text(42,y,t,13.2,'bold')
def page(i,label,title,intro):
    if i>1: c.showPage()
    c.bookmarkPage('p'+str(i));c.addOutlineEntry(title,'p'+str(i))
    box(42,28,12,12,orange);text(63,38,"SIGNAL & DELAY",10,'bold')
    text(570,38,"IE 421    /    DEC 2026    /    SCIENTIFIC REVIEW",8.4,'mono',sub,'right')
    box(42,51,528,1,rule);text(42,78,label.upper(),9,'mono',green)
    text(42,112,title,23,'bold')
    para(135,intro,size=11,step=16,limit=171)
    box(42,747,528,1,rule);text(42,766,"BITCOIN  /  POLYMARKET     •     EXPLORATORY SUPPLEMENT",8,'mono',sub)
    text(570,766,f'{i:02}   /   04',8.6,'mono',ink,'right')
def table(y,columns,rows,edges,height=23,fs=9.1):
    for i,row in enumerate([columns]+rows):
        top=y+height*i
        box(42,top,528,height,ink if i==0 else light if i%2 else '#FFFFFF')
        for j,val in enumerate(row):
            end=(edges+[570])[j+1]
            f='bold' if i==0 else 'regular'
            z=fs-.55 if i==0 else fs
            if pdfmetrics.stringWidth(val,f,z)>end-edges[j]-11:raise ValueError((val,end-edges[j]))
            text(edges[j]+7 if j==0 else end-7,top+height/2+3,val,z,f,'#FFFFFF' if i==0 else ink,'left' if j==0 else 'right')
    box(42,top+height,528,.6,rule)
def note(y,title,body,height):
    box(42,y,528,height,'#E8F5F1');box(42,y,3,height,green)
    text(56,y+19,title,10.4,'bold',green)
    para(y+36,body,56,500,9.7,14,ink,limit=y+height-7)


page(1,"01   /   Main finding", "A repeatable signal, an uncertain lead",
     "Bitcoin jumps on Binance coincide with larger same-direction moves in Polymarket’s five-minute quotes. We can measure that association. These recordings alone cannot establish which market moved first in physical time.")
for i,(x,label,detail) in enumerate([('37 / 37','Positive daily averages','Original matched sets'),('19.42%','Quote arrived first','8,055 selected pairs'),('294 ms','Smallest width gap','Autumn versus August')]):
    xx=42+179*i;box(xx,184,170,81,ink)
    text(xx+11,213,x,20,'bold','#71E8C7' if i==0 else '#FFFFFF')
    text(xx+11,234,label,9.1,'bold','#FFFFFF');text(xx+11,250,detail,8.5,'regular','#D6DEE7')
subhead(296,"What moves within a quarter second?")
para(317,"Every 50 ms, the detector checks whether Bitcoin moved at least 1.5 basis points in 100 ms. It waits five seconds after each trigger. We compare the next 250 ms on venue timestamps with non-shock times drawn in the same contract. A hit is a move of at least one tick in the jump’s direction.",limit=367)
table(379,["2026 · UTC","Shocks","Known hits / scored","Excess","Matched move","Sets"],[
 ["Aug 8–13","890","472 / 735","+54.1 pp","+2.41¢","705"],
 ["Aug 14–21","6,570","4,157 / 4,879","+69.7 pp","+3.96¢","4,375"],
 ["Oct 17–Nov 8","12,642","4,318 / 9,473","+32.5 pp","+1.15¢","8,630"]],[42,149,211,320,393,493])
para(490,"Excess is the difference in observed hit rates, in percentage points (pp). The move in cents uses complete matched sets and subtracts an earlier trend. Positive daily averages refer to that measure. Three dates supply 92% of the August 14–21 shocks.",size=9.6,step=14,limit=525)
subhead(557,"Why arrival order cannot settle the question")
para(578,"The autumn server recorded both feeds. Among pairs selected to put the Binance stamp first, 1,564 quotes arrived first. Holding quotes fixed and using the first qualifying Bitcoin print in the lookback instead of the last print at the grid gives 1,407 reversals (17.47%). The 1.95 pp difference is measurable. Physical order remains uncertain.",limit=631)
note(652,"What the falsification checks rule out","The pre-trigger and reverse tests fail in every sample. A claim that Bitcoin always leads would ignore earlier price changes, shared information, stamp conventions and differences in delivery. The following pages test sensitivity to missing quotes and clock offsets.",81)

page(2,"02   /   Missing outcomes × constant clock shift","When do unobserved quotes matter?",
     "In autumn, the measured hit excess is +32.49 pp. Across all 12,642 shocks in recorded contracts, allowing every unknown outcome to work against the result gives −3.56 pp. The sign for that larger population depends on how missing outcomes are treated.")
subhead(194,"Which scenarios still have a positive 95% band?")
text(42,213,"Assumption severity",8.7,'regular',sub)
for x,col,lab in [(264,'#14826B','Positive'),(349,'#9DA7B4','Includes zero'),(472,'#D36237','Negative')]:
    box(x,205,8,8,col);text(x+13,213,lab,8.5,color=sub)
x0,y0,dx,dy=84,225,480/121,143/21
for i,row in enumerate(m['grid']):
    for j,(v,lo,hi) in enumerate(row):
        color='#14826B' if lo>0 else '#D36237' if hi<0 else '#9DA7B4'
        box(x0+i*dx,y0+(20-j)*dy,dx+.15,dy+.15,color)
for k in range(5):
    text(76,y0+3+dy*(k*5+.5),str(100-k*25)+'%',8.5,'mono',sub,'right')
for i in range(0,121,20):
    x=x0+dx*(i+.5);text(x,383,str(m['offsets_ms'][i]).replace('-','−'),8.5,'mono',sub,'center')
box(x0+60.5*dx,y0,1,143,'#FFFFFF')
text(324,400,"Milliseconds added to the Polymarket quote timestamp",9,'regular',sub,'center')
para(424,"At 0% severity, assign missing shocks and controls their respective observed hit rates within three time-to-expiry groups. At 100%, every missing shock misses and every missing control hits. Severity interpolates between these scenarios. It does not measure the percentage of missing records.",limit=475)
table(484,["Quote shift","Excess halfway","Hourly band touches 0","Point reaches 0 or less"],[
 ["0 ms","+15.09 pp","80% severity","95% severity"],
 ["+100 ms","+4.13 pp","55% severity","65% severity"],
 ["+200 ms","−2.30 pp","35% severity","45% severity"]],[42,144,252,412],21.5,9.1)
para(590,"First tested crossings, in five-point steps. At +100 ms and halfway severity, the 95% band is +0.87 to +7.40 pp by hour and −0.45 to +8.71 pp by day. Each band covers the 2,541 scenarios using 2,000 resamples. A positive shift makes the detector read an earlier quote.",size=9.6,step=14,limit=632)
note(651,"A narrower question gives a stronger result","3,050 of 3,169 unknown shocks had one-sided books. Among 8,952 shocks with a valid starting quote and at least one eligible control, adverse follow-up still leaves +32.39 pp (95% interval +30.05 to +34.69). This exploratory restriction changes the population.",82)

page(3,"03   /   Width of the response","Autumn’s move took longer to unfold",
     "For each group we measure when the average response, less controls, first reaches 25% and 75% of its three-second value. The time between those crossings measures the spread of the response over time. It differs from the time to the first tick.")
subhead(194,"Response width after recomputing the baseline and endpoint")
keys=[('150',green,'Autumn'),('250_all',blue,'August before'),('50_all',orange,'August after')]
for x,(_,col,name) in zip([84,205,358],keys):
    box(x,209,15,2.4,col); text(x+20,213,name,9,'bold',col)
X=lambda v: 84+(v+300)*.79
Y=lambda v: 391-v*0.265
for y in [0,150,300,450,600]:
    box(84,Y(y),474,.55,rule);text(76,Y(y)+3,str(y),8.3,'mono',sub,'right')
box(X(0),232,.7,159,'#A4B0B8')
for k,col,_ in keys:
    pts=[(X(t['offset_ms']),792-Y(t['width_ms'][0])) for t in w["periods"][k]["rows"]]
    c.setLineWidth(2.2);c.setStrokeColor(HexColor(col));c.lines([(*u,*v) for u,v in zip(pts[:-1],pts[1:])])
    c.setFillColor(HexColor(col));c.circle(*pts[12],3,fill=1,stroke=0)
for v in range(-300,301,100):text(X(v),405,str(v).replace('-','−'),8.5,'mono',sub,'center')
text(320,422,"Quote shift in ms   /   Vertical axis shows width in ms",9,'regular',sub,'center')
table(439,["Period","Shocks retained","Width at zero","Range on grid","Min. gap to autumn"],[
 ["August before","900","180.6 ms","126.6–199.0","294.2 ms"],
 ["August after","4,502","119.5 ms","34.4–136.0","357.2 ms"],
 ["Autumn","9,045","502.3 ms","493.2–562.8","—"]],[42,159,261,355,450],22,9.1)
para(548,"We held the eligible windows fixed and varied each period’s shift independently in 25 ms steps. All 1,250 comparisons preserved the ordering. Simultaneous 95% lower bounds for the two gaps were 222 and 285 ms by hour, and 195 and 258 ms by day. Only five dates contribute after the August 17 change.",limit=602)
para(618,"Restricting both shocks and controls to a one-cent initial spread left minimum differences of 282 and 343 ms. Other differences between the two recordings could still matter.",size=9.6,step=14,limit=645)
note(657,"The width itself changes with the clock","Moving August’s post-change quotes 300 ms earlier reduces the remaining three-second move from 4.94¢ to 0.40¢. Width falls from 119.5 to 34.4 ms. Simply sliding a finished curve misses this effect. The cross-period ranking survives the tested constant shifts.",76)

page(4,"04   /   Scientific review and limits","What the evidence lets us claim",
     "August supplies 14 days of PMData books and Binance trades. A different server recorded both feeds over 23 autumn dates. The evidence supports replication on observed quotes. It leaves delivery paths, timestamp stages and missing hours unresolved.")
def item(y,title,body,height):
    text(42,y,title,11,'bold',green);para(y+18,body,size=9.8,step=13.8,limit=y+height-5)
item(199,"01   A finer clock search changes the autumn threshold",
     "Allow each matched set its own worst shift and measure the move in cents. On the original 5 ms grid, the lower band first reached zero at ±60 ms in autumn. Including between-grid timestamps moves that boundary to ±55 ms by hour and ±50 ms by day. At ±55 ms the hourly estimate is still +0.120¢. This is a different test from the shared shift on page 2.",74)
item(282,"02   Event order depends on which pairs are admitted",
     "The reported trade-minus-quote gap fell from 107 to 20 ms among quote-first candidate matches. Allowing both orders within 400 ms gives +54 to −8 ms. The data give no unique correction to venue timestamps.",64)
item(352,"03   Autumn’s first tick came later than the August range",
     "In the August 14–18 comparison around the 11:00 UTC change on August 17, the estimated median first tick fell from 184 to 75 ms. Autumn’s 278 ms exceeded both values. The 252 ms median across completed pairs instead starts at a specific trade and omits unanswered shocks.",64)
item(422,"04   Controls and settlement windows affect the comparison",
     "All 37 daily matched moves are positive under the original non-shock draw. Requiring a quiet Bitcoin return leaves 34 positive dates out of 36 supported dates. For August 14–21, matching the averaging window reduces Binance disagreements from 238 to 110 out of 2,019. Recorded Chainlink averages agree on all 2,019 comparable contracts.",74)
item(505,"05   An alarm can detect a change and miss a constant offset",
     "A 10 ms step triggered an alarm in all 114 blocks originally quiet through minute 70. Adding 30 or 60 ms throughout each block changed none of 245 verdicts. Clock bounds need independent evidence. A quiet alarm cannot certify them.",64)
item(575,"06   The starting quote and the control both affect eligibility",
     "Of 12,642 autumn shocks, 9,546 had a valid two-sided quote at the start. Counting every later loss against the signal leaves +31.97 pp using pooled controls. Requiring a valid control in the same set removes 594 shocks. Weighting each of the remaining 8,952 sets equally gives +32.39 pp.",64)
box(42,650,528,1,rule)
text(42,666,"DATA AND REPRODUCTION",8.6,'mono',sub)
links=[("PMData","https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data"),("Binance","https://github.com/binance/binance-public-data#spot"),("Fahri-5","https://huggingface.co/datasets/Fahri-5/updown-5m-polymarket-raw"),("Polymarket rule history","https://docs.polymarket.com/changelog/predictions"),("RFC 7679 §3.7","https://www.rfc-editor.org/rfc/rfc7679.html#section-3.7")]
x=42
for title,url in links:
    text(x,684,title,9,'bold',blue)
    span=pdfmetrics.stringWidth(title,'bold',9)
    c.linkURL(url,(x,792-688,x+span,792-674),relative=0,thickness=0)
    x+=span+18
para(704,"See protocol.md, followup.md, audit.md and replication.md in the review folder. These exploratory checks reuse historical files. Code and review were assisted by Codex and Claude Code. See README.md for the analysis commands.",size=9,step=12,limit=734)
c.save()
print(out)
