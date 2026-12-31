from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
img = QImage(256, 256, QImage.Format_ARGB32); img.fill(0)
p = QPainter(img); QSvgRenderer("assets/icon.svg").render(p); p.end()
assert img.save("icon.ico"), "icon failed"
