import os; os.environ["QT_QPA_PLATFORM"]="offscreen"
from PySide6.QtWidgets import QApplication, QListWidget
from PySide6.QtGui import QWheelEvent
from PySide6.QtCore import QPointF, QPoint, Qt
import time
app=QApplication([])
import ui_extras as U
l=QListWidget(); [l.addItem("row %d"%i) for i in range(500)]; l.resize(300,300); l.show()
sw=U._SmoothWheel(l)
def wheel(dy):
    e=QWheelEvent(QPointF(50,50),QPointF(50,50),QPoint(0,0),QPoint(0,dy),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
    app.sendEvent(l.viewport(),e)
sb=l.verticalScrollBar(); seen=[]
wheel(-120); wheel(-120)
t=time.time()
while time.time()-t<0.6:
    app.processEvents(); seen.append(sb.value()); time.sleep(0.01)
print(sorted(set(seen))[:8], "final", sb.value(), "target", sw.target)
assert len(set(seen))>5 and abs(sb.value()-192)<=2          # two notches add up, and it glides in many small steps
wheel(120); t=time.time()
while time.time()-t<0.5: app.processEvents(); time.sleep(0.01)
assert abs(sb.value()-96)<=2, sb.value()
print("OK")
