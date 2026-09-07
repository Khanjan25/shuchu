"""Render a flowing enso brush circle: attention gathered into a quiet center."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

root=Path(__file__).resolve().parents[1]/'focus_timer'/'ui'
size=512
image=Image.new('RGBA',(size,size))
draw=ImageDraw.Draw(image)
draw.rounded_rectangle((12,12,500,500),radius=116,fill='#111d35')
glow=Image.new('RGBA',image.size)
g=ImageDraw.Draw(glow)
g.ellipse((100,65,400,365),fill=(103,123,255,110))
image=Image.alpha_composite(image,glow.filter(ImageFilter.GaussianBlur(65)))
draw=ImageDraw.Draw(image)
import math
for i in range(520):
    t=i/519
    angle=math.radians(-55+325*t)
    radius=148+5*math.sin(t*math.pi*2)
    x,y=256+radius*math.cos(angle),256+radius*math.sin(angle)
    width=6+22*math.sin(math.pi*t)**.65
    color=(int(110+95*t),int(135+82*t),255,255)
    draw.ellipse((x-width,y-width,x+width,y+width),fill=color)
mask=Image.new('L',image.size);ImageDraw.Draw(mask).rounded_rectangle((12,12,500,500),radius=116,fill=255)
image.putalpha(mask)
image.save(root/'shuchu.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
image.save(root/'shuchu.png')
