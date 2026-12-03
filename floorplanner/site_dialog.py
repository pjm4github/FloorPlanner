"""0414: the Site dialog -- the plan's location (street address and/or decimal
lat/lon) and the heading of North. A bespoke dialog because the address lines are
free text, which the generic ParametricDialog cannot show. The "Look up online"
button geocodes the typed address into lat/lon (OpenStreetMap Nominatim); the
lat/lon and North can also be set by hand, and North by dragging the on-plan
arrow. On OK the fields are merged into the window's `_site` datum (keeping the
arrow's `pos`), the arrow re-synced and the plan dirtied.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QDialog, QDialogButtonBox,
                             QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QVBoxLayout)

from floorplanner.parametric.site_location import SITE_LOCATION

_ADDRESS_KEYS = ("street", "city", "state", "zip")


class SiteDialog(QDialog):
    def __init__(self, site, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Site Location")
        self.setModal(True)
        self._result = None
        s = dict(site or {})

        self.street = QLineEdit(s.get("street", ""))
        self.city = QLineEdit(s.get("city", ""))
        self.state = QLineEdit(s.get("state", ""))
        self.zip = QLineEdit(s.get("zip", ""))
        self.street.setPlaceholderText("123 Main St")

        self.lat = self._coord(-90.0, 90.0, s.get("lat"))
        self.lon = self._coord(-180.0, 180.0, s.get("lon"))
        self.north = QDoubleSpinBox()
        self.north.setRange(0.0, 360.0)
        self.north.setDecimals(1)
        self.north.setWrapping(True)
        self.north.setSuffix("°")
        self.north.setValue(float(s.get("north_deg", 0.0) or 0.0))

        self.lookup = QPushButton("Look up online")
        self.lookup.setToolTip("Find the latitude / longitude for the address "
                               "above (OpenStreetMap). Only the address is sent.")
        self.lookup.clicked.connect(self._do_lookup)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #6b7280;")

        form = QFormLayout()
        form.addRow("Street", self.street)
        form.addRow("City", self.city)
        form.addRow("State", self.state)
        form.addRow("ZIP", self.zip)
        lookup_row = QHBoxLayout()
        lookup_row.addWidget(self.lookup)
        lookup_row.addWidget(self.status, 1)
        form.addRow("", self._wrap(lookup_row))
        form.addRow("Latitude", self.lat)
        form.addRow("Longitude", self.lon)
        form.addRow("North heading", self.north)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        outer = QVBoxLayout(self)
        outer.addLayout(form)
        outer.addWidget(buttons)

    @staticmethod
    def _coord(lo, hi, value):
        w = QDoubleSpinBox()
        w.setRange(lo, hi)
        w.setDecimals(6)
        w.setSingleStep(0.001)
        w.setValue(float(value or 0.0))
        return w

    @staticmethod
    def _wrap(layout):
        from PyQt6.QtWidgets import QWidget
        w = QWidget()
        layout.setContentsMargins(0, 0, 0, 0)
        w.setLayout(layout)
        return w

    def address_text(self) -> str:
        parts = [self.street.text(), self.city.text(), self.state.text(),
                 self.zip.text()]
        return ", ".join(p.strip() for p in parts if p.strip())

    def _do_lookup(self):
        from floorplanner.geocode import GeocodeError, geocode
        addr = self.address_text()
        if not addr:
            self.status.setText("Enter an address first.")
            return
        self.status.setText("Looking up…")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            lat, lon, name = geocode(addr)
        except GeocodeError as exc:
            self.status.setText(str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.lat.setValue(lat)
        self.lon.setValue(lon)
        self.status.setText(f"Found: {name[:72]}")

    def accept(self):
        num = SITE_LOCATION.normalize({"lat": self.lat.value(),
                                       "lon": self.lon.value(),
                                       "north_deg": self.north.value()})
        addr = {k: w.text().strip() for k, w in (
            ("street", self.street), ("city", self.city),
            ("state", self.state), ("zip", self.zip))}
        self._result = {**addr, **num}
        super().accept()

    def result_site(self):
        """The accepted fields (address + lat/lon/north_deg), or None."""
        return None if self._result is None else dict(self._result)


def open_site_dialog(win) -> None:
    """Open the Site dialog on the window's `_site`; on OK merge the fields in
    (empty address lines dropped, `pos` kept), re-sync the arrow, dirty the
    plan. An external location API sets `_site` the same way."""
    dlg = SiteDialog(win._site, win)
    if not (dlg.exec() and dlg.result_site() is not None):
        return
    merged = {**(win._site or {}), **dlg.result_site()}
    for k in _ADDRESS_KEYS:                    # keep the block tidy
        if not merged.get(k):
            merged.pop(k, None)
    win._site = merged
    if hasattr(win, "refresh_site_marker"):
        win.refresh_site_marker()
    if hasattr(win, "_mark_dirty"):
        win._mark_dirty()
