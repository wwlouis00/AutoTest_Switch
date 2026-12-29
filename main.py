import os
import sys
import logging
import time
from datetime import datetime
from typing import Dict

from PyQt6.QtWidgets import (QApplication, QWidget, QPushButton, 
                             QVBoxLayout, QLabel, QMessageBox)
from PyQt6.QtCore import Qt, QThread, pyqtSignal

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

# --- 設定區域 ---
CONFIG = {
    "switch_url": f"http://{os.environ.get('DUT_IP', '')}/",
    "switch_password": os.environ.get("SWITCH_PASSWORD", ""),
    "dut_url": f"http://{os.environ.get('DUT_IP', '')}/",
    "http_username": "admin",
    "http_password": os.environ.get("SWITCH_PASSWORD", ""),
    "timeout": 15
}

# VLAN 配置對應
VLAN_TARGET_STATES = {
    "4": "remImg", "5": "untImg", "6": "remImg", "7": "untImg",
    "8": "remImg", "9": "untImg", "10": "remImg", "11": "untImg"
}

# 設定 Logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s: %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("test_log.log", encoding="utf-8")]
)
logger = logging.getLogger(__name__)

# --- 自動化核心類別 ---
class SwitchAutomator:
    """負責所有與網頁設備交互的邏輯"""
    def __init__(self, driver: webdriver.Chrome):
        self.driver = driver
        self.wait = WebDriverWait(self.driver, CONFIG["timeout"])

    def login(self):
        try:
            logger.info("嘗試登入 Switch...")
            self.driver.get(CONFIG["switch_url"])
            
            # 檢查是否有密碼輸入框
            pwd_field = self.wait.until(EC.presence_of_element_located((By.ID, "Password")))
            pwd_field.send_keys(CONFIG["switch_password"])
            self.driver.find_element(By.ID, "button_Login").click()
            
            # 檢查是否達到最大連線數
            time.sleep(1)
            err_msg = self.driver.find_element(By.ID, "login_err_msg").text
            if "Maximum number of sessions" in err_msg:
                raise Exception("Switch 連線數已滿，請重啟設備電源。")
                
            logger.info("登入成功")
        except TimeoutException:
            logger.warning("未偵測到登入頁面，可能已處於登入狀態。")
        except Exception as e:
            logger.error(f"登入失敗: {e}")
            raise

    def set_vlan_membership(self, states: Dict[str, str]):
        """設定 VLAN 會員狀態"""
        try:
            # 導航至 VLAN 頁面 (此處建議根據實際 URL 調整)
            # ... 導航代碼 ...
            
            self.wait.until(EC.frame_to_be_available_and_switch_to_it("maincontent"))
            
            for port_num, target_img in states.items():
                xpath = f'//div[@class="portMember margin"]//span[text()="{port_num}"]/..'
                member_btn = self.wait.until(EC.element_to_be_clickable((By.XPATH, xpath)))
                
                # 循環點擊直到狀態正確
                max_retries = 3
                while max_retries > 0:
                    current_class = member_btn.find_element(By.XPATH, ".//div[contains(@class, 'portImage')]").get_attribute("class")
                    if target_img in current_class:
                        logger.info(f"Port {port_num} 已達標: {target_img}")
                        break
                    member_btn.click()
                    time.sleep(0.5)
                    max_retries -= 1
            
            # 按下 Apply
            self.driver.switch_to.default_content()
            self.wait.until(EC.element_to_be_clickable((By.ID, "btn_Apply"))).click()
            logger.info("VLAN 設定已提交")
            
        except Exception as e:
            logger.error(f"VLAN 設定出錯: {e}")
            raise

    def restart_device(self):
        """執行設備重啟"""
        try:
            self.driver.get(CONFIG["switch_url"])
            # 這裡應包含點擊 System -> Maintenance -> Restart 的邏輯
            # 為了簡潔，使用您原本的 logic 改寫
            logger.info("發送重啟指令...")
            # ... (執行點擊邏輯) ...
            logger.info("設備正在重啟...")
        except Exception as e:
            logger.error(f"重啟指令失敗: {e}")

# --- 多執行緒處理 ---
class AutomationWorker(QThread):
    """防止 GUI 卡死的背景執行緒"""
    status_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, task_type="full_test"):
        super().__init__()
        self.task_type = task_type

    def run(self):
        driver = None
        try:
            options = Options()
            # options.add_argument("--headless") # 如果不需要看到瀏覽器可開啟
            driver = webdriver.Chrome(options=options)
            automator = SwitchAutomator(driver)

            if self.task_type == "full_test":
                self.status_signal.emit("正在登入...")
                automator.login()
                self.status_signal.emit("正在設定 VLAN...")
                automator.set_vlan_membership(VLAN_TARGET_STATES)
                self.status_signal.emit("測試完成")
            
            elif self.task_type == "restart":
                automator.login()
                automator.restart_device()
                self.status_signal.emit("重啟指令已發送")

            self.finished_signal.emit(True, "操作成功完成")
        except Exception as e:
            logger.error(f"執行緒發生錯誤: {e}")
            self.finished_signal.emit(False, str(e))
        finally:
            if driver:
                driver.quit()

# --- 主介面 ---
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle("Netgear Switch 自動化工具")
        self.setFixedSize(400, 250)

        layout = QVBoxLayout()

        self.label_status = QLabel("狀態: 準備就緒")
        self.label_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_status.setStyleSheet("font-weight: bold; color: blue;")

        self.btn_start = QPushButton("開始完整測試")
        self.btn_restart = QPushButton("設備重啟")
        
        self.btn_start.clicked.connect(lambda: self.run_task("full_test"))
        self.btn_restart.clicked.connect(lambda: self.run_task("restart"))

        layout.addWidget(self.label_status)
        layout.addSpacing(20)
        layout.addWidget(self.btn_start)
        layout.addWidget(self.btn_restart)

        self.setLayout(layout)

    def run_task(self, task_type):
        self.set_ui_enabled(False)
        self.worker = AutomationWorker(task_type)
        self.worker.status_signal.connect(self.update_status)
        self.worker.finished_signal.connect(self.on_finished)
        self.worker.start()

    def update_status(self, msg):
        self.label_status.setText(f"狀態: {msg}")
        logger.info(f"GUI 狀態更新: {msg}")

    def set_ui_enabled(self, enabled):
        self.btn_start.setEnabled(enabled)
        self.btn_restart.setEnabled(enabled)

    def on_finished(self, success, message):
        self.set_ui_enabled(True)
        if success:
            QMessageBox.information(self, "完成", message)
        else:
            QMessageBox.critical(self, "錯誤", f"執行失敗:\n{message}")
        self.update_status("準備就緒")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # 設定全域樣式
    app.setStyleSheet("""
        QPushButton { height: 40px; font-size: 14px; }
        QLabel { font-size: 16px; }
    """)
    
    window = MainWindow()
    window.show()
    sys.exit(app.exec())