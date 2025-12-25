import os
import json
import zipfile
import tomllib
import requests

from bs4 import BeautifulSoup
from PySide6.QtWidgets import (
    QApplication, QWidget, QFileDialog,
    QVBoxLayout, QHBoxLayout
)
from PySide6.QtWidgets import QTableWidgetItem
from PySide6.QtCore import Qt, QThread, Signal
from qfluentwidgets import FluentIcon as FIF
from PySide6.QtWidgets import QHeaderView

from qfluentwidgets import (
    FluentWindow,
    NavigationItemPosition,
    TableWidget,
    PushButton,
    LineEdit,
    CheckBox,
    TextEdit,
    SubtitleLabel,
    BodyLabel,
    MessageBox,
    InfoBar,
    InfoBarPosition
)

# =========================
# 配置
# =========================
API_BASE = "http://127.0.0.1:65178/s/key="


# =========================
# 模组识别
# =========================
def read_mod_metadata(jar_path: str):
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())

            if "fabric.mod.json" in names:
                with zf.open("fabric.mod.json") as f:
                    data = json.load(f)
                return {"loader": "Fabric", "id": data.get("id")}

            if "META-INF/mods.toml" in names:
                with zf.open("META-INF/mods.toml") as f:
                    data = tomllib.loads(f.read().decode("utf-8"))
                mods = data.get("mods")
                if mods:
                    return {"loader": "Forge", "id": mods[0].get("modId")}
    except Exception:
        return None


def query_mod_address(key: str):
    try:
        r = requests.get(API_BASE + key, timeout=5)
        r.raise_for_status()
        data = r.json()
        if data:
            return data[0].get("address")
    except Exception:
        pass


def parse_server_env(address: str):
    try:
        r = requests.get(address, timeout=10)
        r.raise_for_status()
    except Exception:
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    info = soup.find("div", class_="class-info")
    if not info:
        return None

    text = info.get_text(strip=True)
    if "服务端无效" in text:
        return "!该模组对服务端无效!"
    if "服务端需装" in text:
        return "需要"
    if "服务端可选" in text:
        return "可选"


# =========================
# 扫描线程
# =========================
class ScanThread(QThread):
    result = Signal(str, str, str, str)

    def __init__(self, mods_dir: str):
        super().__init__()
        self.mods_dir = mods_dir

    def run(self):
        for name in sorted(os.listdir(self.mods_dir)):
            if not name.lower().endswith(".jar"):
                continue

            path = os.path.join(self.mods_dir, name)
            meta = read_mod_metadata(path)
            if not meta:
                continue

            key = meta["id"].lower()
            loader = meta["loader"]

            address = query_mod_address(key)
            if not address:
                env = "未收录"
            else:
                env = parse_server_env(address) or "未识别"

            self.result.emit(name, key, loader, env)


# =========================
# 页面：扫描
# =========================
class ScanPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("scanPage")   # ← 必须有这一行

        self.mods_dir = ""

        layout = QVBoxLayout(self)

        layout.addWidget(SubtitleLabel("模组扫描"))
        layout.addWidget(BodyLabel("猫猫会帮你检查哪些模组会把服务端搞炸"))

        self.path_edit = LineEdit()
        self.path_edit.setPlaceholderText("请选择 mods 目录")
        layout.addWidget(self.path_edit)

        btn_layout = QHBoxLayout()
        self.pick_btn = PushButton("📂 选择目录")
        self.scan_btn = PushButton("开始扫描")
        btn_layout.addWidget(self.pick_btn)
        btn_layout.addWidget(self.scan_btn)
        layout.addLayout(btn_layout)

        self.auto_delete = CheckBox("自动删除【服务端无效】模组（危险）")
        layout.addWidget(self.auto_delete)

        self.table = TableWidget(self)
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(
            ["文件名", "ModID", "加载器", "服务端状态"]
        )
        layout.addWidget(self.table)

        self.log = TextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(BodyLabel("日志"))
        layout.addWidget(self.log)

        self.pick_btn.clicked.connect(self.pick_dir)
        self.scan_btn.clicked.connect(self.start_scan)

    def pick_dir(self):
        path = QFileDialog.getExistingDirectory(self, "选择 mods 目录")
        if path:
            self.mods_dir = path
            self.path_edit.setText(path)

    def start_scan(self):
        if not self.mods_dir:
            MessageBox("提示", "你还没选 mods 目录捏", self).exec()
            return

        self.table.setRowCount(0)
        self.log.clear()

        self.thread = ScanThread(self.mods_dir)
        self.thread.result.connect(self.on_result)
        self.thread.start()

        InfoBar.success(
            title="提示",
            content="正在检查模组，请稍等捏",
            position=InfoBarPosition.TOP,
            parent=self
        )

    def on_result(self, file, key, loader, env):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(file))
        self.table.setItem(row, 1, QTableWidgetItem(key))
        self.table.setItem(row, 2, QTableWidgetItem(loader))
        item = QTableWidgetItem(env)
        if env == "!该模组对服务端无效!":
            item.setForeground(Qt.red)
        self.table.setItem(row, 3, item)

        self.log.append(f"{key} [{loader}] → {env}")

        if env == "!该模组对服务端无效!" and self.auto_delete.isChecked():
            try:
                os.remove(os.path.join(self.mods_dir, file))
                self.log.append(f"🗑 已删除：{file}")
            except Exception:
                self.log.append(f"❌ 删除失败：{file}")

        header = self.table.horizontalHeader()

        # 前三列根据内容自适应
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        # 最后一列占满剩余空间
        header.setSectionResizeMode(3, QHeaderView.Stretch)

        # 关闭横向滚动条（可选但推荐）
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)


# =========================
# 页面：关于
# =========================
class AboutPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aboutPage")  # ← 必须有这一行
        layout = QVBoxLayout(self)

        layout.addWidget(SubtitleLabel("关于"))
        layout.addWidget(
            BodyLabel(
                # "猫猫模组体检官\n\n"
                # "✔ 自动识别 Fabric / Forge\n"
                # "✔ 检查服务端兼容性\n"
                # "✔ 帮你吃掉不兼容模组\n\n"
                # "猫猫不会乱删东西，请放心投喂 ฅ^•ω•^ฅ"
            )
        )


# =========================
# 主窗口（侧边导航）
# =========================
class CatModChecker(FluentWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("服务器工具")
        self.resize(920, 600)

        self.scanPage = ScanPage(self)
        self.aboutPage = AboutPage(self)

        self.addSubInterface(
            self.scanPage,
            FIF.SEARCH,
            "模组分类",
            position=NavigationItemPosition.TOP
        )

        self.addSubInterface(
            self.aboutPage,
            FIF.INFO,
            "关于",
            position=NavigationItemPosition.BOTTOM
        )

        self.navigationInterface.setExpandWidth(200)


# =========================
# 入口
# =========================
if __name__ == "__main__":
    app = QApplication([])
    w = CatModChecker()
    w.show()
    app.exec()
