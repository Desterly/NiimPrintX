"""The roll: the label being edited, with its neighbours to the left and right."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView

from NiimPrintX.nimmy.models import MM_PER_INCH, PrinterModel

from .document import Document, ImageItem, TextItem
from .render import image_size, paint_item, place_text, render_label, text_layout
from .theme import GUIDE, Theme

GAP_MM = 3  # Between labels on the roll
CORNER_MM = 1.5
MIN_ITEM_MM = 0.8
SNAP_PX = 6
HANDLE_PX = 10


class CanvasItem(QGraphicsItem):
    """Shows one item of the label and lets the user move and resize it."""

    def __init__(self, data: TextItem | ImageItem, model: PrinterModel, view: "RollView"):
        super().__init__()
        self.data_item = data
        self.model = model
        self.view = view
        self._resize_from = None
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setPos(self._dots(data.x), self._dots(data.y))

    def _dots(self, mm: float) -> float:
        return round(mm / MM_PER_INCH * self.model.dpi)

    def _mm(self, dots: float) -> float:
        return dots / self.model.dpi * MM_PER_INCH

    def box(self) -> QRectF:
        if isinstance(self.data_item, TextItem):
            return text_layout(self.data_item, self.model)[1]
        return QRectF(0, 0, *image_size(self.data_item, self.model))

    @property
    def justified(self) -> bool:
        return isinstance(self.data_item, TextItem) and self.data_item.align in ("justify", "edges")

    @property
    def for_cutting(self) -> bool:
        return self.justified and self.data_item.align == "justify"

    def ink(self) -> QRectF:
        """The part that is visibly printed, used to center things."""
        if isinstance(self.data_item, TextItem):
            path = text_layout(self.data_item, self.model)[0]
            return path.boundingRect() if not path.isEmpty() else self.box()
        return self.box()

    def _handle(self) -> QRectF:
        size = HANDLE_PX / self.view.zoom
        corner = self.box().bottomRight()
        return QRectF(corner.x() - size / 2, corner.y() - size / 2, size, size)

    def boundingRect(self) -> QRectF:
        margin = HANDLE_PX / self.view.zoom
        return self.box().adjusted(-margin, -margin, margin, margin)

    def shape(self):
        path = QPainterPath()
        path.addRect(self.box())
        if self.isSelected():
            path.addRect(self._handle())
        return path

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_item(painter, self.data_item, self.model)
        if self.isSelected():
            pen = QPen(GUIDE, 1.5)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.box())
            painter.setBrush(Qt.GlobalColor.white)
            painter.drawRect(self._handle())

    def refresh(self) -> None:
        """Redraw after the data changed outside the canvas."""
        self.prepareGeometryChange()
        self.setPos(self._dots(self.data_item.x), self._dots(self.data_item.y))
        self.update()

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.scene():
            return self._snap(value)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and self.scene():
            self.data_item.x = self._mm(self.x())
            self.data_item.y = self._mm(self.y())
        elif change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            self.setZValue(1 if value else 0)
        return super().itemChange(change, value)

    def _snap(self, position: QPointF) -> QPointF:
        """Stay on whole printer dots, and catch the middle of the label while dragging."""
        x, y = round(position.x()), round(position.y())
        if self.view.dragging:
            reach = SNAP_PX / self.view.zoom
            ink, label = self.ink(), self.view.label_rect
            to_middle = label.center() - ink.center()
            x = round(to_middle.x()) if abs(to_middle.x() - x) < reach else x
            y = round(to_middle.y()) if abs(to_middle.y() - y) < reach else y
        # Justified text belongs to the whole length of the label
        return QPointF(self._dots(self.data_item.x) if self.justified else x, y)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isSelected() and self._handle().contains(event.pos()):
            box = self.box()
            self._resize_from = (box.width(), box.height(), self.data_item.height, getattr(self.data_item, "width", 0))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if not self._resize_from:
            super().mouseMoveEvent(event)
            return
        box_width, box_height, height, width = self._resize_from
        # Project the pointer on the diagonal, so both directions resize evenly
        point = event.pos()
        factor = (point.x() * box_width + point.y() * box_height) / (box_width**2 + box_height**2)
        if self.justified:  # Its width is fixed
            factor = point.y() / box_height
        factor = max(factor, MIN_ITEM_MM / height, MIN_ITEM_MM / width if width else 0)
        self.prepareGeometryChange()
        self.data_item.height = height * factor
        if width:
            self.data_item.width = width * factor
        self.update()
        self.view.item_changed.emit(False)

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_from:
            self._resize_from = None
            self.view.item_changed.emit(True)
            return
        super().mouseReleaseEvent(event)


class RollView(QGraphicsView):
    selection_changed = Signal()
    item_changed = Signal(bool)  # True when the change is complete, False while dragging
    label_requested = Signal(int)  # Index of a clicked neighbour; one past the end asks for a new label
    text_edit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.zoom = 1.0
        self.dragging = False
        self.label_rect = QRectF(0, 0, 320, 96)
        self.margin_mm = 1.5
        self._document = Document()
        self._index = 0
        self._model: PrinterModel | None = None
        self._backing = QColor("#BCCAD3")
        self._ruler_color = QColor("#172026")
        self._neighbours = {}
        self._positions = []
        self.setScene(QGraphicsScene(self))
        self.scene().selectionChanged.connect(self.selection_changed)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(120)
        self.setAccessibleName("Label")

    def set_theme(self, theme: Theme) -> None:
        self._backing = QColor(theme.backing)
        self._ruler_color = QColor(theme.text)
        self.viewport().update()

    def show_label(self, document: Document, index: int, model: PrinterModel) -> None:
        self._document, self._index, self._model = document, index, model
        self.label_rect = QRectF(0, 0, model.dots(document.size[0]), model.dots(document.size[1]))
        scene = self.scene()
        scene.blockSignals(True)
        scene.clear()
        for data in document.labels[index].items:
            scene.addItem(CanvasItem(data, model, self))
        scene.blockSignals(False)
        self._neighbours = {
            step: render_label(document.labels[index + step], model, document.size, smooth=True)
            for step in (-1, 1)
            if 0 <= index + step < len(document.labels)
        }
        self._fit()
        self.selection_changed.emit()

    def add_item(self, data: TextItem | ImageItem) -> CanvasItem:
        item = CanvasItem(data, self._model, self)
        self.scene().addItem(item)
        self.scene().clearSelection()
        item.setSelected(True)
        return item

    def items_on_label(self) -> list[CanvasItem]:
        return [item for item in self.scene().items() if isinstance(item, CanvasItem)]

    def selected(self) -> list[CanvasItem]:
        return [item for item in self.scene().selectedItems() if isinstance(item, CanvasItem)]

    def _fit(self) -> None:
        width, height = max(self.viewport().width(), 1), max(self.viewport().height(), 1)
        label = self.label_rect
        ruler = 30
        zoom = min(width * 0.7 / label.width(), (height - ruler - 12) / label.height())
        self.zoom = max(zoom, 0.1)
        for item in self.items_on_label():
            item.prepareGeometryChange()
        visible_width, visible_height = width / self.zoom, height / self.zoom
        area = QRectF(0, 0, visible_width, visible_height)
        area.moveCenter(QPointF(label.center().x(), label.center().y() + (ruler - 8) / 2 / self.zoom))
        self.setSceneRect(area)
        self.resetTransform()
        self.scale(self.zoom, self.zoom)
        self.viewport().update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _slot(self, step: int) -> QRectF:
        gap = GAP_MM / MM_PER_INCH * self._model.dpi if self._model else 0
        return self.label_rect.translated(step * (self.label_rect.width() + gap), 0)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, self._backing)
        if not self._model:
            return
        dots_per_mm = self._model.dpi / MM_PER_INCH
        corner = CORNER_MM * dots_per_mm
        painter.setPen(Qt.PenStyle.NoPen)
        for step, picture in self._neighbours.items():
            slot = self._slot(step)
            painter.setOpacity(0.65)
            painter.setBrush(Qt.GlobalColor.white)
            painter.drawRoundedRect(slot, corner, corner)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.drawImage(slot, picture)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setOpacity(1)
        if self._index == len(self._document.labels) - 1:
            self._draw_new_label(painter, self._slot(1), corner)

        painter.setBrush(Qt.GlobalColor.white)
        painter.drawRoundedRect(self.label_rect, corner, corner)
        self._draw_ruler(painter, dots_per_mm)

    def _draw_new_label(self, painter: QPainter, slot: QRectF, corner: float) -> None:
        pen = QPen(self._ruler_color, 1.2, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.setOpacity(0.6)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(slot, corner, corner)
        # In the visible part of the slot
        visible = slot.intersected(self.sceneRect())
        arm = 8 / self.zoom
        middle = visible.center()
        pen.setStyle(Qt.PenStyle.SolidLine)
        pen.setWidthF(2)
        painter.setPen(pen)
        painter.drawLine(middle - QPointF(arm, 0), middle + QPointF(arm, 0))
        painter.drawLine(middle - QPointF(0, arm), middle + QPointF(0, arm))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setOpacity(1)

    def _draw_ruler(self, painter: QPainter, dots_per_mm: float) -> None:
        length = self._document.size[0]
        pen = QPen(self._ruler_color, 1)
        pen.setCosmetic(True)
        top = self.label_rect.bottom() + 6 / self.zoom
        painter.setPen(pen)
        font = QFont(self.font())
        font.setPixelSize(11)
        for mm in range(0, int(length) + 1, 5):
            tick = (8 if mm % 10 == 0 else 5) / self.zoom
            x = mm * dots_per_mm
            painter.drawLine(QPointF(x, top), QPointF(x, top + tick))
        # Text in screen pixels, so it keeps its size at every zoom
        painter.save()
        painter.scale(1 / self.zoom, 1 / self.zoom)
        painter.setFont(font)
        step = 10 if length <= 60 else 20
        marks = list(range(0, int(length) + 1, step))
        for mm in marks:
            text = f"{mm} mm" if mm == marks[-1] else str(mm)
            x = mm * dots_per_mm * self.zoom
            painter.drawText(
                QRectF(x - 30, top * self.zoom + 8, 60, 14),
                Qt.AlignmentFlag.AlignCenter,
                text,
            )
        painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        if not self._model:
            return
        unprintable = max(0.0, (self.label_rect.height() - self._model.head_px) / 2)
        if unprintable:
            tint = QColor(GUIDE)
            tint.setAlpha(60)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tint)
            corner = CORNER_MM / MM_PER_INCH * self._model.dpi
            shape, middle = QPainterPath(), QPainterPath()
            shape.addRoundedRect(self.label_rect, corner, corner)
            middle.addRect(self.label_rect.adjusted(0, unprintable, 0, -unprintable))
            painter.drawPath(shape.subtracted(middle))
        pen = QPen(GUIDE, 1, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self.safe_area())
        for columns in {place_text(i.data_item, i.model).columns for i in self.items_on_label() if i.for_cutting}:
            for number in range(1, columns):
                x = self.label_rect.width() * number / columns
                painter.drawLine(QPointF(x, 0), QPointF(x, self.label_rect.height()))

    def safe_area(self) -> QRectF:
        """The part of the label that prints reliably, in dots."""
        margin = self.margin_mm / MM_PER_INCH * self._model.dpi
        vertical = max(margin, (self.label_rect.height() - self._model.head_px) / 2)
        area = self.label_rect.adjusted(margin, vertical, -margin, -vertical)
        return area if area.isValid() else QRectF(self.label_rect)

    def crowded_items(self) -> list[CanvasItem]:
        """Justified text that is too wide for its place."""
        return [i for i in self.items_on_label() if i.justified and place_text(i.data_item, i.model).fill > 1]

    def has_cut_off_items(self) -> bool:
        """Whether something reaches past the edge of what the printer can reach."""
        if not self._model:
            return False
        unprintable = max(0.0, (self.label_rect.height() - self._model.head_px) / 2)
        # Allow a dot for the soft edges of letters
        printable = self.label_rect.adjusted(-1, unprintable - 1, 1, 1 - unprintable)
        return any(not printable.contains(item.ink().translated(item.pos())) for item in self.items_on_label())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.itemAt(event.position().toPoint()):
            point = self.mapToScene(event.position().toPoint())
            for step in (-1, 1):
                if self._slot(step).contains(point):
                    self.label_requested.emit(self._index + step)
                    return
        super().mousePressEvent(event)
        self._positions = [(item, item.pos()) for item in self.selected()]

    def mouseMoveEvent(self, event) -> None:
        self.dragging = bool(event.buttons() & Qt.MouseButton.LeftButton)
        super().mouseMoveEvent(event)
        self.dragging = False

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if any(item.scene() and item.pos() != before for item, before in self._positions):
            self.item_changed.emit(True)
        self._positions = []

    def mouseDoubleClickEvent(self, event) -> None:
        super().mouseDoubleClickEvent(event)
        selected = self.selected()
        if len(selected) == 1 and isinstance(selected[0].data_item, TextItem):
            self.text_edit_requested.emit()

    def keyPressEvent(self, event) -> None:
        steps = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        if event.key() in steps and self.selected():
            distance = 8 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            dx, dy = steps[event.key()]
            for item in self.selected():
                item.moveBy(dx * distance, dy * distance)
            self.item_changed.emit(True)
            return
        super().keyPressEvent(event)
