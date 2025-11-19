from flask import Flask, request, jsonify
import subprocess
import time
import random
import socket
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
import numpy as np
import pyautogui
import win32gui
import win32con
import win32process
import psutil
import requests  # 新增导入
import threading  # 新增导入

# 初始化Flask应用
app = Flask(__name__)

def get_available_port(min_port=7000, max_port=9999, max_retries=10):
    """
    获取可用的随机端口
    
    Args:
        min_port: 最小端口号
        max_port: 最大端口号
        max_retries: 最大重试次数
    
    Returns:
        int: 可用的端口号，如果找不到则返回None
    """
    for attempt in range(max_retries):
        port = random.randint(min_port, max_port)
        
        # 检查端口是否被占用
        if not is_chrome_running_on_port('127.0.0.1', port):
            print(f"-- 找到可用端口: {port}")
            return port
        else:
            print(f"-- 端口 {port} 已被占用，尝试下一个端口...")
    
    print(f"-- 错误: 在 {max_retries} 次尝试后未找到可用端口")
    return None

def load_passwords_from_file(filename="pass.txt"):
    """
    从配置文件加载手机号和密码的映射关系
    文件格式：mobile|pass
    """
    passwords = {}
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and '|' in line:
                    mobile, password = line.split('|', 1)
                    passwords[mobile] = password
        print(f"-- 从 {filename} 加载了 {len(passwords)} 条密码记录")
    except FileNotFoundError:
        print(f"-- 警告: 配置文件 {filename} 不存在")
    except Exception as e:
        print(f"-- 加载密码文件时出错: {e}")
    
    return passwords

def amazon_login_thread(mobile, brand):
    """
    在新的线程中执行Amazon登录流程
    """
    def run_login():
        try:
            # 从配置文件加载密码
            passwords = load_passwords_from_file()
            
            # 查找对应手机号的密码
            pass_code = passwords.get(mobile)
            if not pass_code:
                print(f"-- 错误: 未找到手机号 {mobile} 对应的密码")
                return
            
            print(f"-- 在新线程中执行登录流程: mobile={mobile}, brand={brand}")
            
            # 调用现有的登录流程
            result = amazon_login_flow(mobile, pass_code, brand)
            
            if result:
                print(f"-- 登录流程执行成功: mobile={mobile}")
            else:
                print(f"-- 登录流程执行失败: mobile={mobile}")
                
        except Exception as e:
            print(f"-- 登录线程执行异常: {e}")
    
    # 创建并启动新线程
    thread = threading.Thread(target=run_login)
    thread.daemon = True  # 设置为守护线程，主程序退出时自动结束
    thread.start()
    
    return thread

@app.route('/amazon/notify-login', methods=['GET'])
def notify_login():
    """
    通知登录接口
    接收参数: mobile, brand
    在新的线程中调用登录接口
    """
    try:
        # 获取请求参数
        mobile = request.args.get('mobile')
        brand = request.args.get('brand', 'amazon')  # 默认为amazon
        
        # 验证必要参数
        if not mobile:
            return jsonify({
                "status": "error",
                "message": "缺少必要参数: mobile"
            }), 400
        
        print(f"-- 接收到通知登录请求: mobile={mobile}, brand={brand}")
        
        # 在新的线程中执行登录流程
        amazon_login_thread(mobile, brand)
        
        # 立即返回接受请求成功的响应
        return jsonify({
            "status": "success",
            "message": "接受请求成功，登录流程已在后台执行",
            "data": {
                "mobile": mobile,
                "brand": brand
            }
        })
        
    except Exception as e:
        print(f"-- 通知登录接口处理异常: {e}")
        return jsonify({
            "status": "error",
            "message": f"服务器内部错误: {str(e)}"
        }), 500

def is_chrome_running_on_port(host, port):
    """
    检查指定端口是否有Chrome浏览器在运行
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            result = sock.connect_ex((host, port))
            return result == 0
    except Exception as e:
        print(f"-- 检查端口 {host}:{port} 时出错: {e}")
        return False

def is_chrome_with_user_data_running(user_data_dir):
    """
    检查是否有使用指定用户数据目录的Chrome进程在运行
    
    Args:
        user_data_dir: 用户数据目录路径
    
    Returns:
        bool: True表示有匹配的Chrome进程在运行
    """
    try:
        target_dir = user_data_dir.replace('/', '\\').lower()
        
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                # 检查是否为Chrome进程
                if proc.info['name'] and 'chrome' in proc.info['name'].lower():
                    cmdline = proc.info['cmdline'] or []
                    cmdline_str = ' '.join(cmdline).lower()
                    
                    # 检查是否包含目标用户数据目录
                    if target_dir in cmdline_str:
                        print(f"-- 发现使用用户数据目录 {user_data_dir} 的Chrome进程 (PID: {proc.info['pid']})")
                        return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
                
        return False
    except Exception as e:
        print(f"-- 检查Chrome进程时出错: {e}")
        return False

def ensure_chrome_ready(user_data_dir, host, port, max_wait_time=60, check_interval=5):
    """
    确保Chrome浏览器就绪状态
    
    检查两种情况：
    1. 指定端口是否有Chrome调试实例
    2. 是否有使用指定用户数据目录的Chrome进程
    
    Args:
        user_data_dir: 用户数据目录路径
        host: 主机地址
        port: 端口号
        max_wait_time: 最大等待时间（秒）
        check_interval: 检查间隔时间（秒）
    
    Returns:
        bool: True表示可以启动新Chrome实例，False表示超时
    """
    print("-- 检查Chrome浏览器状态...")
    
    start_time = time.time()
    check_count = 0
    
    while time.time() - start_time < max_wait_time:
        check_count += 1
        
        # 检查调试端口
        port_in_use = is_chrome_running_on_port(host, port)
        
        # 检查用户数据目录进程
        user_data_in_use = is_chrome_with_user_data_running(user_data_dir)
        
        if port_in_use or user_data_in_use:
            status_msgs = []
            if port_in_use:
                status_msgs.append(f"端口 {host}:{port} 被占用")
            if user_data_in_use:
                status_msgs.append(f"用户数据目录 {user_data_dir} 被使用")
            
            print(f"-- 第{check_count}次检查: {', '.join(status_msgs)}")
            
            if user_data_in_use:
                print(f"-- 用户数据目录被占用，等待 {check_interval} 秒后再次检查...")
                time.sleep(check_interval)
            else:
                # 如果是端口被占用，但不是用户数据目录，可以立即返回False，因为我们会换端口
                print(f"-- 端口被占用但用户数据目录可用，可以尝试其他端口")
                return False
        else:
            print(f"-- 第{check_count}次检查: 端口和用户数据目录都可用，可以启动新Chrome实例")
            return True
    
    print(f"-- 等待超时({max_wait_time}秒)，Chrome仍在运行")
    return False

def random_delay(min_ms, max_ms):
    return random.uniform(min_ms / 1000, max_ms / 1000)

def human_like_delay(min_ms=500, max_ms=2000):
    """模拟人类思考延迟"""
    time.sleep(random_delay(min_ms, max_ms))

def get_chrome_window_by_pid(pid):
    """
    根据进程PID查找Chrome窗口句柄
    """
    def callback(hwnd, hwnds):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd):
            _, found_pid = win32process.GetWindowThreadProcessId(hwnd)
            if found_pid == pid:
                hwnds.append(hwnd)
        return True
    
    hwnds = []
    win32gui.EnumWindows(callback, hwnds)
    return hwnds[0] if hwnds else None

def activate_chrome_window(pid):
    """
    激活Chrome窗口并使其获得焦点
    """
    try:
        # 查找Chrome窗口
        hwnd = get_chrome_window_by_pid(pid)
        if hwnd:
            # 如果窗口最小化，则恢复
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            
            # 将窗口置顶
            win32gui.SetForegroundWindow(hwnd)
            
            # 确保窗口激活
            win32gui.BringWindowToTop(hwnd)
            
            print(f"-- 已激活Chrome窗口 (PID: {pid}, HWND: {hwnd})")
            human_like_delay(500, 1000)
            return True
        else:
            print("-- 未找到Chrome窗口")
            return False
    except Exception as e:
        print(f"-- 激活Chrome窗口失败: {e}")
        return False

def get_viewport_size(driver):
    """获取浏览器视口大小"""
    viewport_width = driver.execute_script("return Math.max(document.documentElement.clientWidth, window.innerWidth || 0)")
    viewport_height = driver.execute_script("return Math.max(document.documentElement.clientHeight, window.innerHeight || 0)")
    return viewport_width, viewport_height

def generate_human_mouse_path(start_x, start_y, end_x, end_y, points=15):
    """
    生成模拟人类鼠标移动的贝塞尔曲线路径，确保在视口范围内
    """
    # 确保起点在视口范围内
    start_x = max(10, min(start_x, 350))
    start_y = max(10, min(start_y, 700))
    
    # 控制点偏移量，增加随机性但限制在合理范围内
    control1_x = start_x + random.randint(-50, 50)
    control1_y = start_y + random.randint(-50, 50)
    control2_x = end_x + random.randint(-50, 50)
    control2_y = end_y + random.randint(-50, 50)
    
    path = []
    for t in np.linspace(0, 1, points):
        # 三次贝塞尔曲线公式
        x = (1-t)**3 * start_x + 3*(1-t)**2*t * control1_x + 3*(1-t)*t**2 * control2_x + t**3 * end_x
        y = (1-t)**3 * start_y + 3*(1-t)**2*t * control1_y + 3*(1-t)*t**2 * control2_y + t**3 * end_y
        path.append((int(x), int(y)))
    
    return path

def human_like_mouse_move(driver, element):
    """
    模拟人类鼠标移动到元素，确保坐标在边界内
    """
    try:
        # 获取视口大小
        viewport_width, viewport_height = get_viewport_size(driver)
        
        # 确保元素在视口中
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        human_like_delay(200, 500)
        
        # 获取元素位置（滚动后重新获取）
        location = element.location_once_scrolled_into_view
        size = element.size
        
        # 计算元素中心点，确保在视口范围内
        center_x = location['x'] + size['width'] / 2
        center_y = location['y'] + size['height'] / 2
        
        # 确保目标点在视口范围内
        center_x = max(10, min(center_x, viewport_width - 10))
        center_y = max(10, min(center_y, viewport_height - 10))
        
        # 生成起始点（在视口范围内）
        start_x = random.randint(50, min(200, viewport_width - 50))
        start_y = random.randint(50, min(200, viewport_height - 50))
        
        # 生成鼠标移动路径
        path = generate_human_mouse_path(start_x, start_y, center_x, center_y)
        
        # 执行鼠标移动
        actions = ActionChains(driver)
        
        # 先移动到起始点（使用相对移动）
        actions.move_by_offset(start_x, start_y)
        actions.perform()
        time.sleep(random_delay(100, 300))
        
        # 沿着路径移动
        prev_x, prev_y = start_x, start_y
        for point in path:
            # 计算相对偏移
            offset_x = point[0] - prev_x
            offset_y = point[1] - prev_y
            
            # 确保偏移量不会太大
            if abs(offset_x) > 100 or abs(offset_y) > 100:
                continue
                
            actions.move_by_offset(offset_x, offset_y)
            actions.perform()
            time.sleep(random_delay(10, 30))
            prev_x, prev_y = point[0], point[1]
        
        # 最终微调，模拟人类瞄准行为
        for _ in range(random.randint(1, 2)):
            offset_x = random.randint(-3, 3)
            offset_y = random.randint(-3, 3)
            actions.move_by_offset(offset_x, offset_y)
            actions.perform()
            time.sleep(random_delay(30, 80))
            
    except Exception as e:
        # print(f"-- 鼠标移动出错: {e}")
        # 备用方案：直接使用Selenium的move_to_element
        actions = ActionChains(driver)
        actions.move_to_element(element).perform()
        human_like_delay(200, 500)

def human_like_click(driver, element):
    """
    模拟人类点击行为
    """
    try:
        # 先移动鼠标到元素
        human_like_mouse_move(driver, element)
        
        # 模拟点击前的短暂停顿（瞄准）
        human_like_delay(100, 300)
        
        # 执行点击
        actions = ActionChains(driver)
        
        # 模拟鼠标按下和释放的微小延迟
        actions.move_to_element(element)
        actions.click_and_hold()
        time.sleep(random_delay(30, 100))
        actions.release()
        actions.perform()
        
        print("-- 模拟人类点击完成")
    except Exception as e:
        print(f"-- 点击出错，使用备用方案: {e}")
        # 备用方案：直接点击
        element.click()

def human_like_type(element, text):
    """
    模拟人类打字行为
    """
    try:
        # 先点击输入框
        element.click()
        human_like_delay(200, 500)
        
        # 清空输入框（模拟人类删除行为）
        element.clear()
        human_like_delay(100, 300)
        
        # 逐个字符输入，模拟人类打字速度
        for char in text:
            element.send_keys(char)
            # 随机延迟，模拟人类打字速度
            delay = random_delay(50, 150)
            time.sleep(delay)
            
            # 偶尔的输入错误和修正（增加真实性）
            if random.random() < 0.03:  # 3%概率模拟输错
                element.send_keys('\b')  # 删除错误字符
                time.sleep(random_delay(80, 200))
                element.send_keys(char)  # 重新输入正确字符
                time.sleep(random_delay(50, 120))
        
        print("-- 模拟人类输入完成")
    except Exception as e:
        print(f"-- 输入出错，使用备用方案: {e}")
        # 备用方案：直接输入
        element.clear()
        element.send_keys(text)

def smart_wait(driver):
    WebDriverWait(driver, 30).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    try:
        WebDriverWait(driver, 10).until(
            lambda d: d.execute_script("return (typeof jQuery === 'undefined') || jQuery.active == 0"))
    except:
        pass
    try:
        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, "body")))
    except:
        pass
    human_like_delay(1500, 2500)

def handle_passkey_modal_with_pyautogui(chrome_process):
    """
    使用pyautogui发送ESC键关闭通行密钥弹窗
    """
    print("-- 尝试使用pyautogui发送ESC键关闭通行密钥弹窗")
    try:
        # 激活Chrome窗口确保获得焦点
        if not activate_chrome_window(chrome_process.pid):
            print("-- 激活窗口失败，尝试备用方案")
            # 备用方案：点击页面其他区域
            pyautogui.click(100, 100)
            human_like_delay(500, 1000)
        
        # 等待弹窗可能出现的短暂时间
        human_like_delay(2000, 3000)
        
        # 使用pyautogui发送ESC键
        pyautogui.press('esc')
        print("-- 已使用pyautogui发送ESC键")
        
        # 等待弹窗关闭
        human_like_delay(1000, 2000)
        
        # 可选：再次发送ESC键确保关闭
        pyautogui.press('esc')
        print("-- 发送第二次ESC键确保关闭")
        human_like_delay(500, 1000)
        
        # 额外备用方案：如果ESC无效，尝试点击页面空白处
        pyautogui.click(200, 200)
        human_like_delay(500, 1000)
        
        return True
    except Exception as e:
        print(f"-- 使用pyautogui发送ESC键失败: {e}")
        return False

def enter_pass_code(driver, pass_code):
    """
    输入密码并提交
    """
    try:
        # 等待密码输入框加载
        print("-- 等待密码输入框加载...")
        code_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH, '//*[@id="ap_password"]'))
        )
        
        # 模拟人类输入密码
        print("-- 输入密码...")
        human_like_type(code_input, pass_code)
        
        # 点击提交按钮
        print("-- 点击提交按钮...")
        submit_button = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.XPATH, '//*[@id="signInSubmit"]'))
        )
        human_like_click(driver, submit_button)
        
        print("-- 密码提交完成")
        return True
    except Exception as e:
        print(f"-- 输入密码失败: {e}")
        return False

def get_page_cookies(driver):
    """
    获取页面cookies并打印输出
    """
    try:
        print("-- 等待页面加载完成...")
        smart_wait(driver)
        
        print("-- 获取页面cookies...")
        cookies = driver.get_cookies()
        cookie_str = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
        print(f"-- 页面cookies信息: {cookie_str}")
        
        return cookie_str
    except Exception as e:
        print(f"-- 获取cookies失败: {e}")
        return None

def start_chrome(mobile, port):
    """
    启动Chrome浏览器并返回进程对象
    
    Args:
        mobile: 手机号，用于用户数据目录
        port: 调试端口号
    """
    chrome_cmd = [
        "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
        f"--remote-debugging-port={port}",
        f"--user-data-dir=c:/ucache/{mobile}",
        "--user-agent=Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.0 Mobile/15E148 Safari/604.1",
        "--window-size=375,812",
        "--disable-features=VizDisplayCompositor"
    ]
    
    try:
        print(f"-- 启动Chrome浏览器 (端口: {port})...")
        chrome_process = subprocess.Popen(
            chrome_cmd,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
        )
        print(f"-- Chrome已启动 (PID: {chrome_process.pid}, 端口: {port})")
        # 等待浏览器初始化
        human_like_delay(2000, 4000)
        return chrome_process
    except Exception as e:
        print(f"-- 启动Chrome失败: {e}")
        return None

def send_update_cookie_request(mobile, brand, cookie_str, page_source):
    """
    向update-cookie接口发送POST请求
    """
    try:
        url = "http://localhost:5000/amazon/update-cookie"
        data = {
            'mobile': mobile,
            'brand': brand,
            'cookie_str': cookie_str,
            'page_source': page_source
        }
        
        print(f"-- 向update-cookie接口发送请求: {url}")
        print(f"-- 请求数据: mobile={mobile}, brand={brand}, cookie_str长度={len(cookie_str)}, page_source长度={len(page_source)}")
        
        response = requests.post(url, data=data, timeout=30)
        
        print(f"-- update-cookie接口响应状态码: {response.status_code}")
        print(f"-- update-cookie接口响应内容: {response.text}")
        
        if response.status_code == 200:
            response_data = response.json()
            if response_data.get('status') == 'success':
                print("-- update-cookie接口调用成功")
                return True
            else:
                print(f"-- update-cookie接口返回失败: {response_data.get('error', 'Unknown error')}")
                return False
        else:
            print(f"-- update-cookie接口请求失败，状态码: {response.status_code}")
            return False
            
    except requests.exceptions.ConnectionError:
        print("-- 无法连接到update-cookie接口，请确保目标服务正在运行")
        return False
    except requests.exceptions.Timeout:
        print("-- update-cookie接口请求超时")
        return False
    except Exception as e:
        print(f"-- 发送update-cookie请求时发生异常: {e}")
        return False

def amazon_login_flow(mobile, pass_code, brand):
    """
    完整的Amazon登录流程
    """
    user_data_dir = f"c:/ucache/{mobile}"
    
    # 获取可用端口
    port = get_available_port()
    if not port:
        print("-- 错误: 无法找到可用端口，退出流程")
        return None
    
    # 检查并确保Chrome浏览器就绪状态
    if not ensure_chrome_ready(user_data_dir, '127.0.0.1', port):
        print("-- Chrome浏览器状态检查失败，退出流程")
        return None

    # 1. 启动Chrome浏览器
    chrome_process = start_chrome(mobile, port)
    if not chrome_process:
        print("-- 无法启动Chrome，退出流程")
        return None
    
    driver = None
    try:
        # 2. 连接调试端口
        chrome_options = Options()
        chrome_options.add_experimental_option("debuggerAddress", f"127.0.0.1:{port}")

        
        driver = webdriver.Chrome(options=chrome_options)
        
        # 移除webdriver属性
        driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        
        print(f"-- WebDriver已连接到Chrome调试端口 {port}")

        # 3. 访问Amazon登录页
        # url = 'https://www.amazon.in/'
        url = 'https://www.amazon.in/ap/signin?ie=UTF8&openid.pape.max_auth_age=0&openid.assoc_handle=inflex&openid.mode=checkid_setup&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0'
        print(f"-- 访问Amazon首页: {url}")
        driver.get(url)
        smart_wait(driver)
        print("-- 登录页加载完成")

        # 4. 点击Sign in按钮（使用模拟人类点击）
        '''
        print("-- 准备点击Sign in按钮")
        signin_button = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.XPATH, '//*[@id="nav-logobar-greeting"]'))
        )
        human_like_click(driver, signin_button)
        smart_wait(driver)
        print("-- Sign in页面加载完成")
        '''

        # 修改部分：添加条件判断逻辑
        try:
            # 检查是否存在手机号输入框
            email_input_element = WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((By.XPATH, '//*[@id="ap_email_login"]'))
            )
            
            # 如果存在，执行原有流程
            print("-- 检测到手机号输入框，执行标准登录流程")
            
            # 5. 输入手机号（使用模拟人类输入）
            print(f"-- 准备输入手机号: {mobile}")
            email_input = WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.XPATH, '//*[@id="ap_email_login"]'))
            )
            human_like_type(email_input, mobile)
            print("-- 手机号输入完成")

            # 6. 点击Continue按钮（使用模拟人类点击）
            print("-- 准备点击Continue按钮")
            continue_button = WebDriverWait(driver, 15).until(
                EC.element_to_be_clickable((By.XPATH, '//*[@id="continue"]/span/input'))
            )
            human_like_click(driver, continue_button)
            smart_wait(driver)
            print("-- Continue页面加载完成")
            
        except:
            # 如果不存在，执行备用流程
            print("-- 未检测到手机号输入框，执行备用流程（点击第一个账号）")
            
            # 5. 点击第一个账号（使用模拟人类点击）
            print("-- 准备点击第一个账号")
            continue_button = WebDriverWait(driver, 15).until(
                EC.element_to_be_clickable((By.XPATH, '//*[@id="ap-account-switcher-container"]/div[1]/div[2]/div[1]/div[2]/a/div/div/div/div/div[2]/div/div/div[1]/div[1]'))
            )
            human_like_click(driver, continue_button)
            smart_wait(driver)
            print("-- 第一个账号点击完成")

        # 7. 处理通行密钥弹窗（新增的关键步骤）
        print("-- 处理通行密钥弹窗")
        handle_passkey_modal_with_pyautogui(chrome_process)
        
        # 8. 输入密码并提交
        if enter_pass_code(driver, pass_code):
            # 9. 根据brand参数访问对应URL
            url_mapping = {
                'amazon': 'https://www.amazon.in/Amazon-Grey-mail-Gift-Card/dp/B018TV9HIM/',
                'apple': 'https://www.amazon.in/Apple-App-Store-3_model-Codes/dp/B0CSYJHSK9',
                'google': 'https://www.amazon.in/Google-Play-Cashback-Delivery-Redeemable/dp/B0DNJ3DJF3/'
            }
            
            # 获取对应的URL，如果brand不在映射中则使用默认值
            url = url_mapping.get(brand, 'https://www.amazon.in/Amazon-Grey-mail-Gift-Card/dp/B018TV9HIM/')
            print(f"-- 根据brand参数 '{brand}' 访问URL: {url}")
            driver.get(url)
            smart_wait(driver)
            
            # 10. 获取页面cookies和页面源码
            cookie_str = get_page_cookies(driver)
            page_source = driver.page_source
            
            # 11. 调用update-cookie接口更新缓存
            print("-- 开始调用update-cookie接口更新缓存...")
            update_success = send_update_cookie_request(mobile, brand, cookie_str, page_source)
            
            if update_success:
                print("-- Amazon登录流程执行成功，缓存已更新")
            else:
                print("-- Amazon登录流程执行成功，但缓存更新失败")
            
            # 返回数据
            return {
                "cookie_str": cookie_str,
                "page_source": page_source,
                "cache_updated": update_success
            }
        else:
            print("-- 密码输入失败")
            return None

    except Exception as e:
        print(f"-- 流程执行失败: {e}")
        return None
    finally:
        # 确保关闭浏览器和进程
        if driver:
            driver.quit()
            print("-- WebDriver已关闭")
        if chrome_process:
            chrome_process.terminate()
            print("-- Chrome进程已终止")

@app.route('/amazon/login', methods=['GET'])
def amazon_login():
    """
    Amazon登录接口
    接收参数: mobile, pass, brand
    """
    try:
        # 获取请求参数
        mobile = request.args.get('mobile')
        pass_code = request.args.get('pass')
        brand = request.args.get('brand', 'amazon')  # 默认为amazon
        
        # 验证必要参数
        if not mobile or not pass_code:
            return jsonify({
                "success": False,
                "message": "缺少必要参数: mobile 和 pass"
            }), 400
        
        print(f"-- 接收到登录请求: mobile={mobile}, brand={brand}")
        
        # 执行登录流程
        result = amazon_login_flow(mobile, pass_code, brand)
        
        if result:
            return jsonify({
                "success": True,
                "message": "登录成功",
                "data": result
            })
        else:
            return jsonify({
                "success": False,
                "message": "登录流程执行失败"
            }), 500
            
    except Exception as e:
        print(f"-- 接口处理异常: {e}")
        return jsonify({
            "success": False,
            "message": f"服务器内部错误: {str(e)}"
        }), 500

# 使用示例
if __name__ == "__main__":
    # 启动Flask应用
    print("-- 启动Flask Web服务...")
    app.run(host='0.0.0.0', port=5010, debug=True)