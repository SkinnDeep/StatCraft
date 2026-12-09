"""Fuzzy Tool Search and Real-Time Menu Locator for StatCraft."""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMenuBar,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def _search_icon_pixmap(color_hex: str, size: int = 15) -> QPixmap:
    """Render a crisp vector magnifying-glass icon tinted to ``color_hex``."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color_hex))
    scale = size / 15.0
    pen.setWidthF(max(1.2, 1.65 * scale))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawEllipse(QRectF(2.0 * scale, 2.0 * scale, 8.2 * scale, 8.2 * scale))
    p.drawLine(QPointF(9.1 * scale, 9.1 * scale), QPointF(12.8 * scale, 12.8 * scale))
    p.end()
    return pm


_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _clean_label(text: str) -> str:
    """Strip Qt mnemonic ampersands while preserving literal '&&' as '&'."""
    return text.replace("&&", "\x00").replace("&", "").replace("\x00", "&").strip()


def _normalize_text(text: str) -> str:
    """Normalize text into lowercase space-separated alphanumeric tokens."""
    low = text.lower().replace("&", " and ")
    return _NON_ALNUM_RE.sub(" ", low).strip()


def _compact_text(text: str) -> str:
    """Normalize text without separators (e.g. 'xbar-r' -> 'xbarr')."""
    return _NON_ALNUM_RE.sub("", text.lower().replace("&", "and"))


TOOL_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "one way": ("anova", "oneway", "single factor", "means", "tukey", "fisher", "dunnett", "hsu"),
    "two way": ("anova", "twoway", "two factor", "interaction"),
    "general linear model": ("glm", "anova", "ancova", "covariate", "fixed factor"),
    "fit regression model": ("ols", "linear regression", "multiple regression", "predict", "vif", "r squared"),
    "fitted line plot": ("flp", "simple linear regression", "quadratic", "cubic", "regression line"),
    "stepwise": ("variable selection", "forward", "backward", "aic", "bic"),
    "best subsets": ("mallows cp", "model selection", "variable selection"),
    "binary logistic": ("logit", "classification", "odds ratio", "roc", "auc"),
    "nominal logistic": ("multinomial", "logistic regression", "classification"),
    "ordinal logistic": ("ordered logit", "proportional odds", "logistic"),
    "partial least squares": ("pls", "chemometrics", "latent"),
    "orthogonal regression": ("deming", "errors in variables"),
    "poisson regression": ("count model", "rate regression", "glm"),
    "gage r r": ("grr", "gauge", "msa", "measurement system", "repeatability", "reproducibility", "ndc"),
    "attribute agreement": ("kappa", "fleiss", "cohen", "concordance", "msa"),
    "type 1 gage": ("cg", "cgk", "bias", "repeatability", "msa"),
    "normal capability": ("cp", "cpk", "pp", "ppk", "process capability", "sigma", "ppm", "lsl", "usl"),
    "nonnormal capability": ("weibull", "lognormal", "gamma", "box cox", "johnson", "ppk", "capability"),
    "capability sixpack": ("6pack", "six pack", "cpk", "ppk", "spc", "capability"),
    "i mr": ("imr", "individuals", "moving range", "spc", "control chart", "shewhart"),
    "xbar r": ("xbarr", "x bar r", "subgroup", "control chart", "spc", "range"),
    "xbar s": ("xbars", "x bar s", "subgroup", "control chart", "spc", "stdev"),
    "p chart": ("proportion", "defective", "attribute control chart", "spc"),
    "u chart": ("defects per unit", "dpu", "attribute control chart", "spc"),
    "np chart": ("number defective", "attribute control chart", "spc"),
    "c chart": ("defect count", "attribute control chart", "spc"),
    "ewma": ("exponentially weighted moving average", "time weighted", "spc"),
    "cusum": ("cumulative sum", "time weighted", "spc"),
    "pareto": ("80 20", "defects", "bar chart", "vital few"),
    "histogram": ("distribution", "frequency", "bins", "bar"),
    "boxplot": ("box plot", "whisker", "quartiles", "outliers", "iqr"),
    "scatterplot": ("scatter plot", "xy plot", "bivariate", "points"),
    "probability plot": ("qq plot", "quantile", "normality", "weibull", "anderson darling"),
    "normality test": ("anderson darling", "shapiro wilk", "kolmogorov smirnov", "ryan joiner", "normal"),
    "1 sample t": ("one sample t", "t test", "mean", "confidence interval", "hypothesis"),
    "2 sample t": ("two sample t", "independent t", "welch", "pooled", "means"),
    "paired t": ("dependent t", "matched pairs", "before after"),
    "1 sample z": ("one sample z", "z test", "known sigma"),
    "correlation": ("pearson", "spearman", "r value", "association"),
    "covariance": ("variance covariance", "matrix"),
    "create factorial": ("doe", "design of experiments", "2 level", "fractional", "full factorial", "split plot"),
    "define custom factorial": ("doe", "custom design", "general full factorial", "blocks"),
    "response surface": ("rsm", "ccd", "central composite", "box behnken", "contour", "surface"),
    "operating window": ("robustness", "drift", "3d", "confirmation", "sweet spot"),
    "mixture": ("simplex", "centroid", "lattice", "extreme vertices", "doe"),
    "parametric distribution": ("weibull", "reliability", "survival", "censoring", "b10", "mtbf"),
    "nonparametric distribution": ("kaplan meier", "reliability", "survival", "censoring"),
    "accelerated life": ("alt", "arrhenius", "eyring", "reliability", "weibull"),
    "packed triangular": ("triangular solve", "linear system", "upper triangular", "matrix"),
    "treenet": ("gradient boosting", "gbm", "decision tree", "boosting"),
    "random forests": ("rf", "cart", "bagging", "classification", "regression"),
    "mars": ("multivariate adaptive regression splines", "spline"),
    "arima": ("time series", "forecast", "autocorrelation", "sarima"),
    "display descriptive": ("summary", "mean", "stdev", "median", "quartiles", "iqr"),
    "command palette": ("search", "find procedure", "tools", "quick launch"),
}


@dataclass(frozen=True)
class MenuToolEntry:
    """A searchable leaf menu item along with its exact cascading menu chain."""

    title: str
    path: Tuple[str, ...]
    breadcrumb: str
    action: QAction
    top_action: QAction
    menu_chain: Tuple[Tuple[QMenu, QAction], ...]
    keywords: Tuple[str, ...] = ()


def _synonyms_for(path: Sequence[str]) -> Tuple[str, ...]:
    joined = _normalize_text(" ".join(path))
    extra: List[str] = []
    seen = set()
    for trigger, words in TOOL_SYNONYMS.items():
        if trigger in joined:
            for word in words:
                if word not in seen:
                    seen.add(word)
                    extra.append(word)
    return tuple(extra)


def collect_menu_tools(menu_bar: QMenuBar) -> List[MenuToolEntry]:
    """Collect every leaf QAction in ``menu_bar`` with its full menu-chain metadata."""
    entries: List[MenuToolEntry] = []
    seen = set()

    def walk(
        menu: QMenu,
        top_action: QAction,
        prefix_titles: Tuple[str, ...],
        chain: Tuple[Tuple[QMenu, QAction], ...],
    ) -> None:
        for act in menu.actions():
            if act.isSeparator():
                continue
            txt = _clean_label(act.text())
            if not txt:
                continue
            next_titles = prefix_titles + (txt,)
            next_chain = chain + ((menu, act),)
            sub = act.menu()
            if sub is not None:
                walk(sub, top_action, next_titles, next_chain)
            else:
                key = (next_titles, id(act))
                if key in seen:
                    continue
                seen.add(key)
                entries.append(
                    MenuToolEntry(
                        title=txt,
                        path=next_titles,
                        breadcrumb=" › ".join(next_titles),
                        action=act,
                        top_action=top_action,
                        menu_chain=next_chain,
                        keywords=_synonyms_for(next_titles),
                    )
                )

    for top_act in menu_bar.actions():
        top_menu = top_act.menu()
        if top_menu is None:
            continue
        top_name = _clean_label(top_act.text())
        if not top_name:
            continue
        walk(top_menu, top_act, (top_name,), ())
    return entries


def collect_menu_actions(menu_bar: QMenuBar) -> List[Tuple[str, QAction]]:
    """Collect ``(breadcrumb_label, QAction)`` pairs recursively from a QMenuBar."""
    return [(" > ".join(entry.path), entry.action) for entry in collect_menu_tools(menu_bar)]


def damerau_levenshtein(source: str, target: str) -> int:
    """Compute optimal string alignment (restricted Damerau-Levenshtein) edit distance."""
    if source == target:
        return 0
    m, n = len(source), len(target)
    if m == 0:
        return n
    if n == 0:
        return m

    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j

    for i in range(1, m + 1):
        sc = source[i - 1]
        for j in range(1, n + 1):
            tc = target[j - 1]
            cost = 0 if sc == tc else 1
            best = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost,
            )
            if i > 1 and j > 1 and sc == target[j - 2] and source[i - 2] == tc:
                trans = dp[i - 2][j - 2] + cost
                if trans < best:
                    best = trans
            dp[i][j] = best
    return dp[m][n]


def _max_edits_for(token: str) -> int:
    n = len(token)
    if n <= 2:
        return 0
    if n <= 4:
        return 1
    if n <= 8:
        return 2
    return 3


def _ordered_subsequence_bonus(query: str, target: str) -> float:
    if not query or len(query) > len(target):
        return 0.0
    pos = 0
    for ch in query:
        pos = target.find(ch, pos)
        if pos == -1:
            return 0.0
        pos += 1
    return len(query) / len(target)


def _score_token_against_words(
    token: str,
    words: Sequence[str],
    norm_text: str,
    compact_text: str,
    acronym: str,
    weight: float,
) -> float:
    if not token:
        return 0.0
    best = 0.0

    if acronym and token == acronym:
        best = max(best, 105.0 * weight)
    elif len(token) >= 2 and acronym.startswith(token):
        best = max(best, 80.0 * weight)

    if token == compact_text:
        best = max(best, 130.0 * weight)
    elif compact_text.startswith(token) and len(token) >= 2:
        best = max(best, 96.0 * weight)

    for idx, word in enumerate(words):
        if word == token:
            best = max(best, (120.0 - min(idx, 4)) * weight)
        elif word.startswith(token):
            best = max(best, (94.0 - min(idx, 4)) * weight)
        elif len(token) >= 3 and token in word:
            best = max(best, 76.0 * weight)

    if len(token) >= 3 and token in compact_text:
        best = max(best, 78.0 * weight)

    max_edits = _max_edits_for(token)
    if max_edits > 0:
        for word in words:
            if abs(len(word) - len(token)) > max_edits:
                continue
            dist = damerau_levenshtein(token, word)
            if dist <= max_edits:
                sim = 1.0 - dist / max(len(token), len(word))
                if sim >= 0.55:
                    best = max(best, (70.0 - 16.0 * dist + 15.0 * sim) * weight)
        if compact_text and abs(len(compact_text) - len(token)) <= max_edits:
            dist = damerau_levenshtein(token, compact_text)
            if dist <= max_edits:
                sim = 1.0 - dist / max(len(token), len(compact_text))
                if sim >= 0.55:
                    best = max(best, (72.0 - 16.0 * dist + 15.0 * sim) * weight)

    if len(token) >= 4 and best == 0.0:
        subseq = _ordered_subsequence_bonus(token, compact_text)
        if subseq >= 0.45:
            ratio = SequenceMatcher(None, token, norm_text).ratio()
            if ratio >= 0.55:
                best = max(best, 44.0 * ratio * weight)

    return best


def score_menu_tool(query: str, entry: MenuToolEntry) -> float:
    """Return relevance score (> 0 for match, 0.0 for non-match) tolerating typos."""
    q_norm = _normalize_text(query)
    if not q_norm:
        return 1.0
    q_tokens = q_norm.split()
    q_compact = _compact_text(query)

    title_norm = _normalize_text(entry.title)
    title_words = title_norm.split()
    title_compact = _compact_text(entry.title)
    title_acronym = "".join(w[0] for w in title_words if w)

    path_norm = _normalize_text(" ".join(entry.path))
    path_words = path_norm.split()
    path_compact = _compact_text(" ".join(entry.path))
    path_acronym = "".join(w[0] for w in path_words if w)

    kw_norm = _normalize_text(" ".join(entry.keywords))
    kw_words = kw_norm.split()
    kw_compact = _compact_text(" ".join(entry.keywords))

    if q_norm == title_norm or (q_compact and q_compact == title_compact):
        return 500.0

    total_score = 0.0
    for token in q_tokens:
        s_title = _score_token_against_words(
            token, title_words, title_norm, title_compact, title_acronym, 1.0
        )
        s_path = _score_token_against_words(
            token, path_words, path_norm, path_compact, path_acronym, 0.72
        )
        s_kw = _score_token_against_words(
            token, kw_words, kw_norm, kw_compact, "", 0.65
        )
        best_tok = max(s_title, s_path, s_kw)
        if best_tok <= 0.0:
            # Also check combined compact title for joined-word queries like "onesamplet".
            if len(q_tokens) == 1 and len(token) >= 5:
                dist = damerau_levenshtein(token, title_compact)
                if dist <= 3 and (1.0 - dist / max(len(token), len(title_compact))) >= 0.60:
                    best_tok = 68.0 - 12.0 * dist
        if best_tok <= 0.0:
            return 0.0
        total_score += best_tok

    if q_norm in title_norm:
        total_score += 55.0
    elif title_norm.startswith(q_norm):
        total_score += 70.0
    elif q_compact and q_compact in title_compact:
        total_score += 45.0

    if len(q_compact) >= 4:
        ratio = SequenceMatcher(None, q_compact, title_compact).ratio()
        if ratio >= 0.60:
            total_score += 30.0 * ratio

    return total_score


def search_menu_tools(
    query: str,
    tools: Sequence[MenuToolEntry],
    limit: int = 40,
) -> List[Tuple[MenuToolEntry, float]]:
    """Search ``tools`` with typo tolerance and return ranked ``(entry, score)`` pairs."""
    if not query.strip():
        return [(tool, 1.0) for tool in tools[:limit]]
    scored: List[Tuple[MenuToolEntry, float]] = []
    for entry in tools:
        score = score_menu_tool(query, entry)
        if score > 0.0:
            scored.append((entry, score))
    scored.sort(
        key=lambda pair: (
            -pair[1],
            0 if pair[0].action.isEnabled() else 1,
            len(pair[0].title),
            pair[0].breadcrumb,
        )
    )
    return scored[:limit]


class MenuLocationCallout(QFrame):
    """Non-activating floating callout pointing to the located menu item."""

    def __init__(self, parent: Optional[QWidget] = None, dark_mode: bool = False):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setObjectName("menuLocationCallout")
        self._dark_mode = bool(dark_mode)
        self._pulse_active = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 12, 7)
        layout.setSpacing(8)

        self.arrow_label = QLabel("◀")
        self.arrow_label.setObjectName("menuCalloutArrow")
        self.arrow_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.arrow_label)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.path_label = QLabel("")
        self.path_label.setObjectName("menuCalloutPath")
        text_col.addWidget(self.path_label)

        self.hint_label = QLabel("")
        self.hint_label.setObjectName("menuCalloutHint")
        text_col.addWidget(self.hint_label)
        layout.addLayout(text_col)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(260)
        self._pulse_timer.timeout.connect(self._toggle_pulse)
        self._pulse_steps = 0

        self.apply_theme(self._dark_mode)

    def apply_theme(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        self._refresh_style()

    def _refresh_style(self) -> None:
        accent = "#38bdf8" if self._dark_mode else "#0284c7"
        pulse_border = "#f59e0b" if self._pulse_active else accent
        border_w = "2px" if self._pulse_active else "1.5px"
        if self._dark_mode:
            self.setStyleSheet(
                f"QFrame#menuLocationCallout {{ background-color: #18181b; border: {border_w} solid {pulse_border}; border-radius: 10px; }}"
                f"QLabel#menuCalloutArrow {{ color: {accent}; font-weight: 800; font-size: 11pt; }}"
                "QLabel#menuCalloutPath { color: #f4f4f5; font-weight: 700; font-size: 9pt; }"
                "QLabel#menuCalloutHint { color: #a1a1aa; font-size: 8pt; }"
            )
        else:
            self.setStyleSheet(
                f"QFrame#menuLocationCallout {{ background-color: #ffffff; border: {border_w} solid {pulse_border}; border-radius: 10px; }}"
                f"QLabel#menuCalloutArrow {{ color: {accent}; font-weight: 800; font-size: 11pt; }}"
                "QLabel#menuCalloutPath { color: #0f172a; font-weight: 700; font-size: 9pt; }"
                "QLabel#menuCalloutHint { color: #475569; font-size: 8pt; }"
            )

    def _toggle_pulse(self) -> None:
        self._pulse_steps += 1
        self._pulse_active = not self._pulse_active
        self._refresh_style()
        if self._pulse_steps >= 6:
            self._pulse_timer.stop()
            self._pulse_active = False
            self._refresh_style()

    def show_location(self, entry: MenuToolEntry, pos: QPoint, arrow: str = "◀") -> None:
        self.arrow_label.setText(arrow)
        self.path_label.setText(entry.breadcrumb)
        if entry.action.isEnabled():
            self.hint_label.setText("Click the highlighted menu item to open")
        else:
            self.hint_label.setText("Currently disabled — requires active data or model")
        self.adjustSize()
        self.move(pos)
        self.show()
        self.raise_()
        self._pulse_steps = 0
        self._pulse_active = True
        self._refresh_style()
        self._pulse_timer.start()


class MenuPathLocator(QObject):
    """Opens and highlights the cascading menu hierarchy to reveal a searched tool."""

    located = Signal(object)

    def __init__(self, parent: QWidget, menu_bar: QMenuBar, dark_mode: bool = False):
        super().__init__(parent)
        self.owner = parent
        self.menu_bar = menu_bar
        self.open_menus: List[QMenu] = []
        self.current_entry: Optional[MenuToolEntry] = None
        self._locating = False
        self._connected_menus: List[QMenu] = []
        self.callout = MenuLocationCallout(parent, dark_mode=dark_mode)

    def apply_theme(self, dark_mode: bool) -> None:
        self.callout.apply_theme(dark_mode)

    def clear(self) -> None:
        self._locating = True
        try:
            self._disconnect_hide_hooks()
            self.callout._pulse_timer.stop()
            self.callout.hide()
            for menu in reversed(self.open_menus):
                try:
                    menu.hide()
                except RuntimeError:
                    pass
            self.open_menus.clear()
            self.current_entry = None
        finally:
            self._locating = False

    def _disconnect_hide_hooks(self) -> None:
        for menu in self._connected_menus:
            try:
                menu.aboutToHide.disconnect(self._on_leaf_hidden)
            except (RuntimeError, TypeError):
                pass
        self._connected_menus.clear()

    def _on_leaf_hidden(self) -> None:
        if self._locating:
            return
        self.clear()

    @staticmethod
    def _available_geometry(anchor: QPoint) -> Optional[QRect]:
        screen = QApplication.screenAt(anchor) or QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    def locate(self, entry: MenuToolEntry) -> None:
        """Open every menu along ``entry.menu_chain`` non-blockingly and highlight the leaf."""
        self.clear()
        if not entry.menu_chain:
            return
        self._locating = True
        try:
            self.current_entry = entry
            self.menu_bar.setActiveAction(entry.top_action)
            opened: List[QMenu] = []

            for depth, (menu, act) in enumerate(entry.menu_chain):
                if depth == 0:
                    top_rect = self.menu_bar.actionGeometry(entry.top_action)
                    pos = self.menu_bar.mapToGlobal(top_rect.bottomLeft())
                else:
                    prev_menu, prev_act = entry.menu_chain[depth - 1]
                    prev_rect = prev_menu.actionGeometry(prev_act)
                    pos = prev_menu.mapToGlobal(prev_rect.topRight())
                    avail = self._available_geometry(pos)
                    hint_w = menu.sizeHint().width() or 220
                    if avail is not None and pos.x() + hint_w > avail.right():
                        pos = prev_menu.mapToGlobal(prev_rect.topLeft()) - QPoint(hint_w, 0)

                avail = self._available_geometry(pos)
                if avail is not None:
                    hint = menu.sizeHint()
                    x = max(avail.left(), min(pos.x(), avail.right() - max(hint.width(), 160)))
                    y = max(avail.top(), min(pos.y(), avail.bottom() - max(hint.height(), 80)))
                    pos = QPoint(x, y)

                menu.popup(pos)
                menu.setActiveAction(act)
                opened.append(menu)

            self.open_menus = opened
            leaf_menu, leaf_act = entry.menu_chain[-1]
            leaf_menu.aboutToHide.connect(self._on_leaf_hidden)
            self._connected_menus.append(leaf_menu)

            leaf_rect = leaf_menu.actionGeometry(leaf_act)
            callout_pos = leaf_menu.mapToGlobal(leaf_rect.topRight()) + QPoint(10, -4)
            arrow = "◀"
            avail = self._available_geometry(callout_pos)
            self.callout.adjustSize()
            cw = max(self.callout.sizeHint().width(), 240)
            ch = max(self.callout.sizeHint().height(), 46)
            if avail is not None and callout_pos.x() + cw > avail.right():
                callout_pos = leaf_menu.mapToGlobal(leaf_rect.topLeft()) - QPoint(cw + 10, 4)
                arrow = "▶"
            if avail is not None:
                cx = max(avail.left() + 4, min(callout_pos.x(), avail.right() - cw - 4))
                cy = max(avail.top() + 4, min(callout_pos.y(), avail.bottom() - ch - 4))
                callout_pos = QPoint(cx, cy)
            self.callout.show_location(entry, callout_pos, arrow=arrow)
            self.located.emit(entry)
        finally:
            self._locating = False


class _ToolResultRow(QWidget):
    """Two-line result row displaying tool title, full menu breadcrumb, and an optional Open button."""

    locate_requested = Signal(object)
    launch_requested = Signal(object)

    def __init__(
        self,
        entry: MenuToolEntry,
        dark_mode: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.entry = entry
        enabled = entry.action.isEnabled()

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 6, 10, 6)
        outer.setSpacing(10)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        title_lbl = QLabel(entry.title + ("" if enabled else "  (unavailable)"))
        title_font = QFont(title_lbl.font())
        title_font.setBold(True)
        title_lbl.setFont(title_font)
        if dark_mode:
            title_lbl.setStyleSheet(
                "color: #f4f4f5; background: transparent;"
                if enabled
                else "color: #71717a; background: transparent;"
            )
        else:
            title_lbl.setStyleSheet(
                "color: #0f172a; background: transparent;"
                if enabled
                else "color: #94a3b8; background: transparent;"
            )
        text_col.addWidget(title_lbl)

        crumb_lbl = QLabel(entry.breadcrumb)
        crumb_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        crumb_lbl.setStyleSheet(
            "color: #a1a1aa; font-size: 8pt; background: transparent;"
            if dark_mode
            else "color: #64748b; font-size: 8pt; background: transparent;"
        )
        text_col.addWidget(crumb_lbl)
        outer.addLayout(text_col, 1)

        if enabled:
            open_btn = QToolButton(self)
            open_btn.setText("Open")
            open_btn.setToolTip("Open this tool directly (Ctrl+Enter)")
            open_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.setStyleSheet(
                "QToolButton { border: 1px solid #3f3f46; border-radius: 6px; padding: 3px 9px; font-size: 8pt; font-weight: 600; color: #e4e4e7; background: #27272a; }"
                "QToolButton:hover { background: #0284c7; border-color: #0284c7; color: #ffffff; }"
                if dark_mode
                else "QToolButton { border: 1px solid #cbd5e1; border-radius: 6px; padding: 3px 9px; font-size: 8pt; font-weight: 600; color: #334155; background: #f8fafc; }"
                "QToolButton:hover { background: #0284c7; border-color: #0284c7; color: #ffffff; }"
            )
            open_btn.clicked.connect(lambda _checked=False, e=entry: self.launch_requested.emit(e))
            outer.addWidget(open_btn)


class ToolSearchPopup(QFrame):
    """Non-activating live results dropdown anchored beneath ``ToolSearchBar``."""

    entry_locate_requested = Signal(object)
    entry_launch_requested = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None, dark_mode: bool = False):
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setObjectName("toolSearchPopup")
        self._dark_mode = bool(dark_mode)
        self._entries: List[MenuToolEntry] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.results_list = QListWidget(self)
        self.results_list.setObjectName("toolSearchResults")
        self.results_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.results_list.setMinimumWidth(0)
        self.results_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results_list.itemClicked.connect(self._on_item_clicked)
        self.results_list.itemActivated.connect(self._on_item_clicked)
        layout.addWidget(self.results_list, 1)

        self.hint_label = QLabel("Click or Enter to locate in menu  ·  Ctrl+Enter or Open to launch  ·  Esc to close")
        self.hint_label.setObjectName("toolSearchHint")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

        self.resize(500, 360)
        self.apply_theme(self._dark_mode)

    def apply_theme(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        if dark_mode:
            self.setStyleSheet(
                "QFrame#toolSearchPopup { background-color: #18181b; border: 1px solid #3f3f46; border-radius: 12px; }"
                "QListWidget#toolSearchResults { background-color: #1f1f23; border: 1px solid #27272a; border-radius: 8px; outline: none; padding: 2px; }"
                "QListWidget#toolSearchResults::item { border-bottom: 1px solid #27272a; border-radius: 6px; }"
                "QListWidget#toolSearchResults::item:selected { background-color: #0c4a6e; }"
                "QLabel#toolSearchHint { color: #a1a1aa; font-size: 7.5pt; padding: 2px 4px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame#toolSearchPopup { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 12px; }"
                "QListWidget#toolSearchResults { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; outline: none; padding: 2px; }"
                "QListWidget#toolSearchResults::item { border-bottom: 1px solid #f1f5f9; border-radius: 6px; }"
                "QListWidget#toolSearchResults::item:selected { background-color: #e0f2fe; }"
                "QLabel#toolSearchHint { color: #64748b; font-size: 7.5pt; padding: 2px 4px; }"
            )

    def set_results(self, scored: Sequence[Tuple[MenuToolEntry, float]], query: str) -> None:
        self.results_list.clear()
        self._entries = [entry for entry, _ in scored]
        if not self._entries:
            empty = QListWidgetItem(f"No matching tools for '{query.strip()}'")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.results_list.addItem(empty)
            return

        for entry in self._entries:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, entry)
            row = _ToolResultRow(entry, dark_mode=self._dark_mode, parent=self.results_list)
            row.launch_requested.connect(self.entry_launch_requested.emit)
            item.setSizeHint(QSize(460, max(46, row.sizeHint().height())))
            self.results_list.addItem(item)
            self.results_list.setItemWidget(item, row)
        self.results_list.setCurrentRow(0)

    def current_entry(self) -> Optional[MenuToolEntry]:
        item = self.results_list.currentItem()
        if item is None:
            return None
        data = item.data(Qt.ItemDataRole.UserRole)
        return data if isinstance(data, MenuToolEntry) else None

    def move_selection(self, delta: int) -> None:
        count = self.results_list.count()
        if count <= 0 or not self._entries:
            return
        cur = self.results_list.currentRow()
        if cur < 0:
            nxt = 0
        else:
            nxt = max(0, min(count - 1, cur + delta))
        self.results_list.setCurrentRow(nxt)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        entry = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(entry, MenuToolEntry):
            self.entry_locate_requested.emit(entry)


class ToolSearchBar(QWidget):
    """Modern pill-shaped top search input driving real-time menu location."""

    def __init__(
        self,
        parent: QWidget,
        menu_bar: QMenuBar,
        locator: MenuPathLocator,
        *,
        icon: Optional[QIcon] = None,
        dark_mode: bool = False,
    ):
        super().__init__(parent)
        self.owner = parent
        self.menu_bar = menu_bar
        self.locator = locator
        self._dark_mode = bool(dark_mode)
        self._focused = False
        self._cached_tools: Optional[List[MenuToolEntry]] = None
        self.setObjectName("toolSearchBar")
        self.setFixedHeight(28)
        self.setMinimumWidth(300)
        self.setMaximumWidth(460)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.pill = QFrame(self)
        self.pill.setObjectName("toolSearchPill")
        self.pill.setProperty("focused", False)
        outer.addWidget(self.pill)

        layout = QHBoxLayout(self.pill)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(8)

        self.icon_label = QLabel(self.pill)
        self.icon_label.setObjectName("toolSearchIcon")
        self.icon_label.setFixedSize(15, 15)
        layout.addWidget(self.icon_label)

        self.query_edit = QLineEdit(self.pill)
        self.query_edit.setObjectName("toolSearchInput")
        self.query_edit.setFrame(False)
        self.query_edit.setPlaceholderText("Search StatCraft tools, analyses, graphs…")
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.textChanged.connect(self._on_text_changed)
        self.query_edit.installEventFilter(self)
        layout.addWidget(self.query_edit, 1)

        self.shortcut_badge = QLabel("Ctrl+K", self.pill)
        self.shortcut_badge.setObjectName("toolSearchShortcut")
        self.shortcut_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.shortcut_badge)

        self.popup = ToolSearchPopup(parent, dark_mode=self._dark_mode)
        self.popup.entry_locate_requested.connect(self.locate_entry)
        self.popup.entry_launch_requested.connect(self.launch_entry)

        self.apply_theme(self._dark_mode)

    def sizeHint(self) -> QSize:
        return QSize(440, 28)

    def invalidate_cache(self) -> None:
        self._cached_tools = None

    def _tools(self) -> List[MenuToolEntry]:
        if self._cached_tools is None:
            self._cached_tools = collect_menu_tools(self.menu_bar)
        return self._cached_tools

    def _refresh_search_icon(self) -> None:
        if self._dark_mode:
            color = "#38bdf8" if self._focused else "#94a3b8"
        else:
            color = "#0284c7" if self._focused else "#64748b"
        self.icon_label.setPixmap(_search_icon_pixmap(color, 15))

    def _set_focused_visual(self, focused: bool) -> None:
        self._focused = bool(focused)
        self.pill.setProperty("focused", self._focused)
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)
        self.pill.update()
        self._refresh_search_icon()

    def apply_theme(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        self.popup.apply_theme(self._dark_mode)
        if dark_mode:
            self.setStyleSheet(
                "QWidget#toolSearchBar { background: transparent; }"
                "QFrame#toolSearchPill { background-color: #202024; border: 1px solid #3f3f46; border-radius: 14px; }"
                "QFrame#toolSearchPill:hover { border-color: #52525b; }"
                "QFrame#toolSearchPill[focused=\"true\"] { background-color: #18181b; border: 1.5px solid #38bdf8; }"
                "QLabel#toolSearchIcon { background: transparent; }"
                "QLineEdit#toolSearchInput { background: transparent; color: #f4f4f5; border: none; padding: 1px 0px; font-size: 9pt; selection-background-color: #0284c7; }"
                "QLabel#toolSearchShortcut { background-color: #27272a; color: #a1a1aa; border: 1px solid #3f3f46; border-radius: 5px; padding: 1px 6px; font-size: 7.5pt; font-weight: 600; }"
            )
        else:
            self.setStyleSheet(
                "QWidget#toolSearchBar { background: transparent; }"
                "QFrame#toolSearchPill { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 14px; }"
                "QFrame#toolSearchPill:hover { border-color: #94a3b8; }"
                "QFrame#toolSearchPill[focused=\"true\"] { background-color: #ffffff; border: 1.5px solid #0284c7; }"
                "QLabel#toolSearchIcon { background: transparent; }"
                "QLineEdit#toolSearchInput { background: transparent; color: #0f172a; border: none; padding: 1px 0px; font-size: 9pt; selection-background-color: #bae6fd; }"
                "QLabel#toolSearchShortcut { background-color: #f1f5f9; color: #64748b; border: 1px solid #e2e8f0; border-radius: 5px; padding: 1px 6px; font-size: 7.5pt; font-weight: 600; }"
            )
        self._refresh_search_icon()

    def focus_search(self) -> None:
        self.locator.clear()
        self.invalidate_cache()
        self.query_edit.setFocus()
        self.query_edit.selectAll()
        self._update_popup(self.query_edit.text())

    def hide_popup(self) -> None:
        self.popup.hide()

    def _position_popup(self) -> None:
        pw = max(self.width() + 60, 500)
        ph = min(380, max(130, self.popup.sizeHint().height()))
        center_bottom = self.mapToGlobal(QPoint(self.width() // 2, self.height() + 6))
        avail = MenuPathLocator._available_geometry(center_bottom)
        if avail is not None:
            pw = min(pw, max(320, avail.width() - 16))
        anchor = QPoint(center_bottom.x() - pw // 2, center_bottom.y())
        if avail is not None:
            x = max(avail.left() + 4, min(anchor.x(), avail.right() - pw - 4))
            y = max(avail.top() + 4, min(anchor.y(), avail.bottom() - ph - 4))
            anchor = QPoint(x, y)
        self.popup.setFixedWidth(pw)
        self.popup.resize(pw, ph)
        self.popup.move(anchor)

    def _update_popup(self, text: str) -> None:
        scored = search_menu_tools(text, self._tools(), limit=40)
        self.popup.set_results(scored, text)
        self._position_popup()
        self.popup.show()
        self.popup.raise_()

    def _on_text_changed(self, text: str) -> None:
        self.shortcut_badge.setVisible(not bool(text))
        if not text.strip() and not self.query_edit.hasFocus():
            self.hide_popup()
            return
        self._update_popup(text)

    def locate_entry(self, entry: Optional[MenuToolEntry]) -> None:
        if entry is None:
            return
        self.hide_popup()
        self.query_edit.clearFocus()
        self.locator.locate(entry)

    def launch_entry(self, entry: Optional[MenuToolEntry]) -> None:
        if entry is None:
            return
        self.hide_popup()
        self.locator.clear()
        if entry.action.isEnabled():
            entry.action.trigger()

    def eventFilter(self, obj, event):
        if obj is self.query_edit:
            etype = event.type()
            if etype == QEvent.Type.MouseButtonPress or etype == QEvent.Type.FocusIn:
                self._set_focused_visual(True)
                self.invalidate_cache()
                self._update_popup(self.query_edit.text())
            elif etype == QEvent.Type.FocusOut:
                self._set_focused_visual(False)
                # Defer so clicking an item or Open button in ToolSearchPopup fires first.
                QTimer.singleShot(120, self._hide_if_unfocused)
            elif etype == QEvent.Type.KeyPress:
                key = event.key()
                mods = event.modifiers()
                if key == Qt.Key.Key_Escape:
                    self.hide_popup()
                    self.query_edit.clearFocus()
                    return True
                if key == Qt.Key.Key_Down:
                    if not self.popup.isVisible():
                        self._update_popup(self.query_edit.text())
                    else:
                        self.popup.move_selection(1)
                    return True
                if key == Qt.Key.Key_Up:
                    if self.popup.isVisible():
                        self.popup.move_selection(-1)
                    return True
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    entry = self.popup.current_entry()
                    if entry is None:
                        matches = search_menu_tools(self.query_edit.text(), self._tools(), limit=1)
                        entry = matches[0][0] if matches else None
                    if entry is not None:
                        if mods & Qt.KeyboardModifier.ControlModifier:
                            self.launch_entry(entry)
                        else:
                            self.locate_entry(entry)
                    return True
        return super().eventFilter(obj, event)

    def _hide_if_unfocused(self) -> None:
        if not self.query_edit.hasFocus() and not self.popup.underMouse():
            self.hide_popup()


class ToolSearchHeaderBar(QFrame):
    """Full-width top header bar hosting a horizontally centered ``ToolSearchBar``."""

    def __init__(
        self,
        parent: QWidget,
        menu_bar: QMenuBar,
        locator: MenuPathLocator,
        *,
        app_icon: Optional[QIcon] = None,
        icon: Optional[QIcon] = None,
        dark_mode: bool = False,
    ):
        super().__init__(parent)
        self.setObjectName("toolSearchHeader")
        self.setFixedHeight(34)
        self._dark_mode = bool(dark_mode)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 3, 12, 3)
        row.setSpacing(10)

        left_slot = QWidget(self)
        left_slot.setObjectName("toolSearchHeaderLeft")
        left_slot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        left_lay = QHBoxLayout(left_slot)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(6)
        if app_icon is not None and not app_icon.isNull():
            brand_icon = QLabel(left_slot)
            brand_icon.setPixmap(app_icon.pixmap(16, 16))
            brand_icon.setFixedSize(16, 16)
            left_lay.addWidget(brand_icon)
        self.brand_label = QLabel("StatCraft", left_slot)
        self.brand_label.setObjectName("toolSearchBrand")
        left_lay.addWidget(self.brand_label)
        left_lay.addStretch(1)
        row.addWidget(left_slot, 1)

        self.search_bar = ToolSearchBar(
            parent,
            menu_bar,
            locator,
            icon=icon,
            dark_mode=self._dark_mode,
        )
        row.addWidget(self.search_bar, 0, Qt.AlignmentFlag.AlignCenter)

        right_slot = QWidget(self)
        right_slot.setObjectName("toolSearchHeaderRight")
        right_slot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(right_slot, 1)

        self.apply_theme(self._dark_mode)

    def apply_theme(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        if dark_mode:
            self.setStyleSheet(
                "QFrame#toolSearchHeader { background-color: #141417; border-bottom: 1px solid #27272a; }"
                "QLabel#toolSearchBrand { color: #f4f4f5; font-weight: 700; font-size: 9.5pt; background: transparent; }"
                "QWidget#toolSearchHeaderLeft, QWidget#toolSearchHeaderRight { background: transparent; }"
            )
        else:
            self.setStyleSheet(
                "QFrame#toolSearchHeader { background-color: #f1f5f9; border-bottom: 1px solid #e2e8f0; }"
                "QLabel#toolSearchBrand { color: #0f172a; font-weight: 700; font-size: 9.5pt; background: transparent; }"
                "QWidget#toolSearchHeaderLeft, QWidget#toolSearchHeaderRight { background: transparent; }"
            )
        self.search_bar.apply_theme(self._dark_mode)


class CommandPaletteDialog(QDialog):
    """VS Code-style Ctrl+K fuzzy launcher/locator dialog for StatCraft procedures."""

    def __init__(self, parent: Optional[QWidget], actions: List[Tuple[str, QAction]], dark_mode: bool = False):
        super().__init__(parent)
        self.setWindowTitle("StatCraft Command Palette")
        self.resize(580, 400)
        self.all_actions = actions
        self.selected_action: Optional[QAction] = None

        self._entries: List[MenuToolEntry] = []
        for label, act in actions:
            parts = tuple(p.strip() for p in label.split(">") if p.strip()) or (label.strip(),)
            self._entries.append(
                MenuToolEntry(
                    title=parts[-1],
                    path=parts,
                    breadcrumb=" › ".join(parts),
                    action=act,
                    top_action=act,
                    menu_chain=(),
                    keywords=_synonyms_for(parts),
                )
            )

        if dark_mode:
            self.setStyleSheet("""
                QDialog { background-color: #18181b; color: #f4f4f5; }
                QLineEdit { background-color: #27272a; color: #ffffff; border: 1.5px solid #38bdf8; border-radius: 6px; padding: 8px 10px; font-size: 10pt; }
                QListWidget { background-color: #1f1f23; color: #e4e4e7; border: 1px solid #3f3f46; border-radius: 6px; padding: 4px; }
                QListWidget::item { padding: 6px 10px; border-radius: 4px; }
                QListWidget::item:selected { background-color: #0284c7; color: #ffffff; font-weight: 600; }
                QLabel { color: #a1a1aa; font-size: 8.5pt; }
            """)
        else:
            self.setStyleSheet("""
                QDialog { background-color: #f8fafc; color: #0f172a; }
                QLineEdit { background-color: #ffffff; color: #0f172a; border: 1.5px solid #0284c7; border-radius: 6px; padding: 8px 10px; font-size: 10pt; }
                QListWidget { background-color: #ffffff; color: #1e293b; border: 1px solid #cbd5e1; border-radius: 6px; padding: 4px; }
                QListWidget::item { padding: 6px 10px; border-radius: 4px; }
                QListWidget::item:selected { background-color: #0284c7; color: #ffffff; font-weight: 600; }
                QLabel { color: #64748b; font-size: 8.5pt; }
            """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Type procedure name (e.g. Random Forests, REML, Tornado, Pareto, Mars)…")
        self.query_edit.textChanged.connect(self._refresh_list)
        self.query_edit.installEventFilter(self)
        layout.addWidget(self.query_edit)

        self.results_list = QListWidget()
        self.results_list.itemActivated.connect(lambda _: self._accept_current())
        layout.addWidget(self.results_list, 1)

        hint = QLabel("Up/Down to navigate  ·  Enter to launch  ·  Esc to close")
        layout.addWidget(hint)

        self._refresh_list("")
        self.query_edit.setFocus()

    def eventFilter(self, obj, event):
        if obj is self.query_edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Down and self.results_list.count() > 0:
                nxt = min(self.results_list.count() - 1, max(0, self.results_list.currentRow() + 1))
                self.results_list.setCurrentRow(nxt)
                return True
            if key == Qt.Key.Key_Up and self.results_list.count() > 0:
                prv = max(0, self.results_list.currentRow() - 1)
                self.results_list.setCurrentRow(prv)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._accept_current()
                return True
        return super().eventFilter(obj, event)

    def _refresh_list(self, text: str) -> None:
        self.results_list.clear()
        for entry, _score in search_menu_tools(text, self._entries, limit=60):
            label = " > ".join(entry.path)
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, entry.action)
            self.results_list.addItem(item)
        if self.results_list.count() > 0:
            self.results_list.setCurrentRow(0)

    def _accept_current(self) -> None:
        item = self.results_list.currentItem()
        if item is not None:
            self.selected_action = item.data(Qt.ItemDataRole.UserRole)
            self.accept()
