import sys
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QGraphicsLineItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


# ---------- Базовые утилиты ----------
def divisors(n: int) -> List[int]:
    """Все натуральные делители n (включая 1 и n)."""
    if n <= 0:
        return []
    res: List[int] = []
    i = 1
    while i * i <= n:
        if n % i == 0:
            res.append(i)
            if i != n // i:
                res.append(n // i)
        i += 1
    return res


def proper_divisors(n: int) -> List[int]:
    """Собственные делители (без 1 и n)."""
    return [d for d in divisors(n) if 1 < d < n]


def implies(a: bool, b: bool) -> bool:
    return (not a) or b


def normalize(a: int, b: int) -> Tuple[int, int]:
    return (a, b) if a <= b else (b, a)


# ---------- Спецификация множеств ----------
@dataclass
class SetSpec:
    kind: str  # interval | divisors | list
    a: int = 0
    b: int = 0
    num: int = 0
    raw_list: str = ""

    def build(self) -> Callable[[int], bool]:
        """Возвращает функцию принадлежности для этого множества."""
        if self.kind == "interval":
            lft, rgt = normalize(self.a, self.b)
            return lambda x, l=lft, r=rgt: l <= x <= r
        if self.kind == "divisors":
            items = set(proper_divisors(self.num))
            return lambda x, s=items: x in s
        if self.kind == "list":
            try:
                items = {int(v.strip()) for v in self.raw_list.split(",") if v.strip() != ""}
            except ValueError:
                items = set()
            return lambda x, s=items: x in s
        return lambda _x: False

    def description(self) -> str:
        if self.kind == "interval":
            l, r = normalize(self.a, self.b)
            return f"[{l}; {r}]"
        if self.kind == "divisors":
            return f"собств. делители {self.num}"
        if self.kind == "list":
            return f"{{{self.raw_list}}}"
        return "—"


class SetEditor(QWidget):
    """Редактор одного множества (P/Q/R)."""

    def __init__(self, title: str, default_left: int, default_right: int):
        super().__init__()
        self.title = title
        layout = QHBoxLayout()
        layout.addWidget(QLabel(f"{title}:"))

        self.kind_box = QComboBox()
        self.kind_box.addItems(["interval", "divisors", "list"])
        layout.addWidget(self.kind_box)

        self.left = QSpinBox()
        self.left.setRange(-20_000, 20_000)
        self.left.setValue(default_left)
        self.right = QSpinBox()
        self.right.setRange(-20_000, 20_000)
        self.right.setValue(default_right)
        layout.addWidget(QLabel("["))
        layout.addWidget(self.left)
        layout.addWidget(QLabel(";"))
        layout.addWidget(self.right)
        layout.addWidget(QLabel("]"))

        self.div_num = QSpinBox()
        self.div_num.setRange(2, 100_000)
        self.div_num.setValue(120)
        layout.addWidget(QLabel("n="))
        layout.addWidget(self.div_num)

        self.list_edit = QLineEdit("1, 2, 3")
        self.list_edit.setPlaceholderText("например: 2,5,7")
        layout.addWidget(self.list_edit)

        layout.addStretch()
        self.setLayout(layout)
        self.kind_box.currentTextChanged.connect(self._sync_visibility)
        self._sync_visibility(self.kind_box.currentText())

    def _sync_visibility(self, kind: str):
        interval_vis = kind == "interval"
        divisors_vis = kind == "divisors"
        list_vis = kind == "list"
        for w in (self.left, self.right):
            w.setVisible(interval_vis)
        self.div_num.setVisible(divisors_vis)
        self.list_edit.setVisible(list_vis)

    def spec(self) -> SetSpec:
        kind = self.kind_box.currentText()
        return SetSpec(
            kind=kind,
            a=self.left.value(),
            b=self.right.value(),
            num=self.div_num.value(),
            raw_list=self.list_edit.text(),
        )


# ---------- Визуализация ----------
class SegmentView(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setMinimumHeight(160)
        self.setRenderHints(self.renderHints())

    def draw_segments(self, segments: List[Tuple[str, Tuple[int, int], QColor]], center: int = 0):
        self.scene.clear()
        if not segments:
            return

        min_x = min(seg[1][0] for seg in segments)
        max_x = max(seg[1][1] for seg in segments)
        pad = max(2, (max_x - min_x) // 10)
        left = min_x - pad
        right = max_x + pad
        width = 500
        height = 120
        self.setSceneRect(0, 0, width, height)

        def to_px(x: int) -> float:
            return (x - left) / (right - left + 1e-6) * width

        # baseline
        pen_axis = QPen(QColor("#999"))
        self.scene.addLine(0, height / 2, width, height / 2, pen_axis)

        for name, (l, r), color in segments:
            l_px = to_px(l)
            r_px = to_px(r)
            pen = QPen(color, 8, Qt.SolidLine, Qt.RoundCap)
            self.scene.addLine(l_px, height / 2, r_px, height / 2, pen)
            # label
            lbl = self.scene.addText(f"{name}: [{l}; {r}]")
            lbl.setDefaultTextColor(color)
            lbl.setPos(l_px, height / 2 - 30)

        # center marker
        c_px = to_px(center)
        pen_c = QPen(QColor("#444"))
        pen_c.setWidth(1)
        self.scene.addLine(c_px, height / 2 - 40, c_px, height / 2 + 40, pen_c)


# ---------- Решатель ----------
def build_membership(set_specs: Dict[str, SetSpec]) -> Dict[str, Callable[[int], bool]]:
    return {name: spec.build() for name, spec in set_specs.items()}


def eval_predicate(expr: str, x_val: int, memberships: Dict[str, Callable[[int], bool]]) -> bool:
    # доступные функции в выражении
    local_funcs = {
        "inA": memberships.get("A", lambda _x: False),
        "inP": memberships.get("P", lambda _x: False),
        "inQ": memberships.get("Q", lambda _x: False),
        "inR": memberships.get("R", lambda _x: False),
        "imp": implies,
    }
    # подменяем символы ∧∨¬→ на python-подобные
    prepared = (
        expr.replace("∧", " and ")
        .replace("&", " and ")
        .replace("∨", " or ")
        .replace("|", " or ")
        .replace("¬", " not ")
        .replace("!", " not ")
    )

    # заменяем "->" на вызов imp; делаем это справа налево чтобы сохранить ассоциативность
    def fold_imp(s: str) -> str:
        if "->" not in s:
            return s
        parts = s.rsplit("->", 1)
        left, right = parts[0], parts[1]
        return f"imp(({fold_imp(left)}), ({right}))"

    prepared = fold_imp(prepared)

    # Поддержка x∈P / x in P
    prepared = prepared.replace("∈", " in ")
    prepared = prepared.replace(" in A", " inA(x)")
    prepared = prepared.replace(" in P", " inP(x)")
    prepared = prepared.replace(" in Q", " inQ(x)")
    prepared = prepared.replace(" in R", " inR(x)")
    prepared = prepared.replace("x∈A", "inA(x)")
    prepared = prepared.replace("x∈P", "inP(x)")
    prepared = prepared.replace("x∈Q", "inQ(x)")
    prepared = prepared.replace("x∈R", "inR(x)")

    safe_globals: Dict[str, object] = {"__builtins__": {}}
    safe_locals: Dict[str, object] = dict(local_funcs, x=x_val)
    return bool(eval(prepared, safe_globals, safe_locals))


def enumerate_intervals(
    expr: str,
    base_memberships: Dict[str, Callable[[int], bool]],
    a_min: int,
    a_max: int,
    x_min: int,
    x_max: int,
) -> List[Tuple[int, int]]:
    """Все отрезки A=[l;r], для которых выражение истинно при любом x из диапазона."""
    feasible: List[Tuple[int, int]] = []
    for l in range(a_min, a_max + 1):
        for r in range(l, a_max + 1):
            memberships = dict(base_memberships)
            memberships["A"] = lambda x, l=l, r=r: l <= x <= r
            ok = True
            for x in range(x_min, x_max + 1):
                if not eval_predicate(expr, x, memberships):
                    ok = False
                    break
            if ok:
                feasible.append((l, r))
    return feasible


def choose_interval(feasible: List[Tuple[int, int]], mode: str) -> Tuple[int, int]:
    if not feasible:
        return (0, 0)
    if mode == "min_length":
        return min(feasible, key=lambda t: (t[1] - t[0], t[0], t[1]))
    if mode == "max_length":
        return max(feasible, key=lambda t: (t[1] - t[0], -t[0], -t[1]))
    if mode == "min_left":
        return min(feasible, key=lambda t: (t[0], t[1]))
    if mode == "max_left":
        return max(feasible, key=lambda t: (t[0], -t[1]))
    if mode == "min_right":
        return min(feasible, key=lambda t: (t[1], t[0]))
    if mode == "max_right":
        return max(feasible, key=lambda t: (t[1], -t[0]))
    return feasible[0]


# ---------- UI общей задачи ----------
class GeneralSolverTab(QWidget):
    def __init__(self):
        super().__init__()
        main = QVBoxLayout()

        # Верхняя панель: множества
        sets_box = QVBoxLayout()
        sets_box.addWidget(QLabel("Множества (P/Q/R) и переменный отрезок A:"))
        self.editor_p = SetEditor("P", 25, 64)
        self.editor_q = SetEditor("Q", 40, 115)
        self.editor_r = SetEditor("R", 0, 0)
        sets_box.addWidget(self.editor_p)
        sets_box.addWidget(self.editor_q)
        sets_box.addWidget(self.editor_r)
        main.addLayout(sets_box)

        # Предикат
        form = QFormLayout()
        self.expr_edit = QLineEdit("imp(inQ(x) and not inA(x), not inP(x))")
        self.expr_edit.setPlaceholderText("например: imp(inQ(x) and not inA(x), not inP(x))")
        form.addRow("Предикат f(x):", self.expr_edit)

        hint = QLabel(
            "Доступно: inA(x), inP(x), inQ(x), inR(x), imp(a,b).\n"
            "Используйте and/or/not или символы ∧ ∨ ¬, импликация ->.\n"
            "Можно писать x∈P, x in P, inQ(x) и т.п."
        )
        hint.setWordWrap(True)
        form.addRow(hint)

        # Диапазоны
        self.x_min = QSpinBox()
        self.x_min.setRange(-50_000, 50_000)
        self.x_min.setValue(-200)
        self.x_max = QSpinBox()
        self.x_max.setRange(-50_000, 50_000)
        self.x_max.setValue(200)

        self.a_min = QSpinBox()
        self.a_min.setRange(-50_000, 50_000)
        self.a_min.setValue(0)
        self.a_max = QSpinBox()
        self.a_max.setRange(-50_000, 50_000)
        self.a_max.setValue(150)

        xr = QHBoxLayout()
        xr.addWidget(QLabel("x ∈ ["))
        xr.addWidget(self.x_min)
        xr.addWidget(QLabel(";"))
        xr.addWidget(self.x_max)
        xr.addWidget(QLabel("]"))
        ar = QHBoxLayout()
        ar.addWidget(QLabel("Границы поиска A: ["))
        ar.addWidget(self.a_min)
        ar.addWidget(QLabel(";"))
        ar.addWidget(self.a_max)
        ar.addWidget(QLabel("]"))
        form.addRow(xr)
        form.addRow(ar)

        # Режим задачи
        self.mode_box = QComboBox()
        self.mode_box.addItem("Минимальная длина A", "min_length")
        self.mode_box.addItem("Максимальная длина A", "max_length")
        self.mode_box.addItem("Минимальный левый конец A", "min_left")
        self.mode_box.addItem("Максимальный левый конец A", "max_left")
        self.mode_box.addItem("Минимальный правый конец A", "min_right")
        self.mode_box.addItem("Максимальный правый конец A", "max_right")
        form.addRow("Цель:", self.mode_box)

        main.addLayout(form)

        # Кнопки
        btns = QHBoxLayout()
        self.run_btn = QPushButton("Решить")
        self.run_btn.clicked.connect(self.handle_run)
        btns.addWidget(self.run_btn)
        btns.addStretch()
        main.addLayout(btns)

        # Вывод
        self.output = QTextBrowser()
        self.output.setMinimumHeight(140)
        main.addWidget(self.output)

        # Визуализация
        self.view = SegmentView()
        main.addWidget(QLabel("Визуализация отрезков:"))
        main.addWidget(self.view)

        self.setLayout(main)

    def handle_run(self):
        expr = self.expr_edit.text().strip()
        x_min, x_max = normalize(self.x_min.value(), self.x_max.value())
        a_min, a_max = normalize(self.a_min.value(), self.a_max.value())

        specs = {
            "P": self.editor_p.spec(),
            "Q": self.editor_q.spec(),
            "R": self.editor_r.spec(),
        }
        base_memberships = build_membership(specs)

        feasible = enumerate_intervals(expr, base_memberships, a_min, a_max, x_min, x_max)
        if not feasible:
            self.output.setText("Не найдено ни одного отрезка A в заданном диапазоне.")
            self.view.scene.clear()
            return

        mode = self.mode_box.currentData()
        best = choose_interval(feasible, mode)
        l, r = best
        length = r - l

        desc = "\n".join(
            f"{name}: {spec.description()}" for name, spec in specs.items()
        )
        self.output.setText(
            f"Найдено подходящих отрезков: {len(feasible)}\n"
            f"Выбранный A: [{l}; {r}] (длина {length})\n\n"
            f"Множества:\n{desc}"
        )

        colors = [QColor("#007acc"), QColor("#f18f01"), QColor("#8f3aa7"), QColor("#2d9f6f")]
        segs: List[Tuple[str, Tuple[int, int], QColor]] = []
        for idx, (name, spec) in enumerate(specs.items()):
            if spec.kind == "interval":
                segs.append((name, normalize(spec.a, spec.b), colors[idx % len(colors)]))
        segs.append(("A", (l, r), QColor("#d32f2f")))
        self.view.draw_segments(segs)


# ---------- Главное окно ----------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Решатель задания 15 (ЕГЭ информатика)")
        self.resize(900, 720)

        tabs = QTabWidget()
        tabs.addTab(GeneralSolverTab(), "Универсальный решатель")

        header = QLabel(
            "Введите множества, предикат f(x) и выберите цель. "
            "Доступные функции: inA/inP/inQ/inR, imp(a,b). Отрезки замкнутые."
        )
        header.setWordWrap(True)
        header.setAlignment(Qt.AlignCenter)
        tabs.setCornerWidget(header, Qt.TopLeftCorner)

        self.setCentralWidget(tabs)


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

