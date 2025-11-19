import time
import random
import re
import json
import requests
import urllib.parse
import urllib3
import subprocess
import psutil
import os
import socket
from flask import Flask, request, jsonify
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import StaleElementReferenceException, WebDriverException
from bs4 import BeautifulSoup
from datetime import datetime, timedelta

# 禁用SSL警告（仅用于开发环境）
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
app = Flask(__name__)

# ====================== 代理配置支持 ======================
def parse_proxy_config(proxy_str):
    """
    解析代理配置字符串
    支持格式:
    - HTTP/HTTPS代理: ip:port:username:password
    - SOCKS5代理: socks5://username:password@ip:port
    返回: 代理配置字典或None
    """
    if not proxy_str:
        return None
    
    try:
        # 检查是否为SOCKS5代理格式
        if proxy_str.startswith('socks5://'):
            # SOCKS5代理格式: socks5://username:password@ip:port
            proxy_parts = proxy_str.replace('socks5://', '').split('@')
            if len(proxy_parts) != 2:
                myprint(f"SOCKS5代理配置格式错误，应为 socks5://username:password@ip:port，实际为: {proxy_str}")
                return None
            
            auth_part = proxy_parts[0]
            host_part = proxy_parts[1]
            
            # 解析认证信息
            if ':' in auth_part:
                proxy_username, proxy_password = auth_part.split(':', 1)
            else:
                proxy_username, proxy_password = '', ''
            
            # 解析主机和端口
            if ':' in host_part:
                proxy_ip, proxy_port = host_part.split(':', 1)
            else:
                myprint(f"SOCKS5代理配置格式错误，缺少端口: {proxy_str}")
                return None
            
            # 构建SOCKS5代理URL
            if proxy_username and proxy_password:
                proxy_url = f"socks5h://{proxy_username}:{proxy_password}@{proxy_ip}:{proxy_port}"
            else:
                proxy_url = f"socks5h://{proxy_ip}:{proxy_port}"
            
            return {
                "http": proxy_url,
                "https": proxy_url
            }
        
        else:
            # 原有HTTP/HTTPS代理格式: ip:port:username:password
            parts = proxy_str.split(':')
            if len(parts) != 4:
                myprint(f"代理配置格式错误，应为 ip:port:username:password 或 socks5://username:password@ip:port，实际为: {proxy_str}")
                return None
            
            proxy_ip, proxy_port, proxy_username, proxy_password = parts
            
            # 构建HTTP代理URL
            proxy_url = f"http://{proxy_username}:{proxy_password}@{proxy_ip}:{proxy_port}"
            
            return {
                "http": proxy_url,
                "https": proxy_url
            }
            
    except Exception as e:
        myprint(f"解析代理配置失败: {str(e)}")
        return None

def send_request_with_proxy(url, method='GET', proxy_str=None, **kwargs):
    """
    发送HTTP请求，支持代理配置
    如果proxy_str不为空且URL包含amazon.in，则使用代理
    """
    if proxy_str and 'amazon.in' in url:
        proxies = parse_proxy_config(proxy_str)
        if proxies:
            kwargs['proxies'] = proxies
            myprint(f"使用代理访问: {url}")
    
    try:
        if method.upper() == 'GET':
            response = requests.get(url, **kwargs)
        elif method.upper() == 'POST':
            response = requests.post(url, **kwargs)
        else:
            raise ValueError(f"不支持的HTTP方法: {method}")
        
        return response
    except Exception as e:
        myprint_all(f"HTTP请求失败: {str(e)}")
        raise

# ====================== 日志函数 ======================
def myprint(*args, **kwargs):
    """
    替换print函数，将文本写入本地文件
    文件路径：log/detail/$date/run-detail-$mobile.txt
    """
    # 获取当前日期
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    # 从全局变量获取mobile，如果没有则使用默认值
    mobile = getattr(myprint, 'current_mobile', 'unknown')
    
    # 创建日志目录
    log_dir = f"log/detail/{current_date}"
    os.makedirs(log_dir, exist_ok=True)
    
    # 日志文件路径
    log_file = f"{log_dir}/run-detail-{mobile}.txt"
    
    # 格式化输出内容
    content = ' '.join(str(arg) for arg in args)
    if kwargs:
        content += ' ' + ' '.join(f"{key}={value}" for key, value in kwargs.items())
    
    # 添加时间戳
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_content = f"[{timestamp}] {content}\n"
    
    # 写入文件
    with open(log_file, 'a', encoding='utf-8') as f:
        f.write(log_content)
    
    # 同时在控制台输出（可选）
    print(*args, **kwargs)

# ====================== 全部日志函数 ======================
def myprint_all(*args, **kwargs): 
    # 同时在控制台输出（可选）
    myprint(*args, **kwargs)
    # print(*args, **kwargs)

def log_success(mobile, amount, email, function_name, status="success"):
    """
    记录成功状态到独立日志文件 log/run-log.txt
    """
    # 创建日志目录
    os.makedirs("log", exist_ok=True)
    
    # 日志文件路径
    log_file = "log/run-log.txt"
    
    # 准备日志数据
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_data = {
        "timestamp": timestamp,
        "mobile": mobile,
        "amount": amount,
        "email": email,
        "function": function_name,
        "status": status
    }
    
    # 写入文件
    with open(log_file, 'a', encoding='utf-8') as f:
        f.write(json.dumps(log_data) + '\n')

# ====================== 查询日志函数 ======================
def query_log(*args, **kwargs):
    """
    查询专用日志函数，将文本写入本地文件
    文件路径：log/query/$date/query-detail-$mobile.txt
    """
    # 获取当前日期
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    # 从全局变量获取mobile，如果没有则使用默认值
    mobile = getattr(query_log, 'current_mobile', 'unknown')
    
    # 创建查询日志目录
    log_dir = f"log/query/{current_date}"
    os.makedirs(log_dir, exist_ok=True)
    
    # 日志文件路径
    log_file = f"{log_dir}/query-detail-{mobile}.txt"
    
    # 格式化输出内容
    content = ' '.join(str(arg) for arg in args)
    if kwargs:
        content += ' ' + ' '.join(f"{key}={value}" for key, value in kwargs.items())
    
    # 添加时间戳
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_content = f"[{timestamp}] {content}\n"
    
    # 写入文件
    with open(log_file, 'a', encoding='utf-8') as f:
        f.write(log_content)
    
    # 同时在控制台输出（可选）
    print(*args, **kwargs)

def log_query_result(mobile, nocache, status, orders_count=0, error_msg=None):
    """
    记录查询结果到独立日志文件 log/query-log.txt
    """
    # 创建日志目录
    os.makedirs("log", exist_ok=True)
    
    # 日志文件路径
    log_file = "log/query-log.txt"
    
    # 准备日志数据
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_data = {
        "timestamp": timestamp,
        "mobile": mobile,
        "nocache": nocache,
        "status": status,
        "orders_count": orders_count,
        "error_msg": error_msg
    }
    
    # 写入文件
    with open(log_file, 'a', encoding='utf-8') as f:
        f.write(json.dumps(log_data) + '\n')

def load_config():
    """从config.txt加载配置"""
    config = {
        'cache_expiry_hours': 5,  # 默认值
        'auth_token': '',
        'cache_file': 'cache_data.json'  # 新增缓存文件配置
    }
    
    try:
        if os.path.exists('config.txt'):
            with open('config.txt', 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and '=' in line and not line.startswith('#'):
                        key, value = line.split('=', 1)
                        key = key.strip()
                        value = value.strip()
                        
                        if key == 'cache_expiry_hours':
                            try:
                                config[key] = int(value)
                            except ValueError:
                                myprint(f"配置错误: {key} 的值 '{value}' 不是有效的整数，使用默认值 5")
                        elif key in ['auth_token', 'cache_file']:  # 新增cache_file
                            config[key] = value
    except Exception as e:
        myprint(f"加载配置文件失败: {str(e)}，使用默认配置")
    
    return config

# 加载配置
CONFIG = load_config()
CACHE_EXPIRY_HOURS = CONFIG['cache_expiry_hours']
CACHE_FILE = CONFIG['cache_file']  # 新增缓存文件路径
myprint(f"缓存配置加载完成: cache_expiry_hours={CACHE_EXPIRY_HOURS}, cache_file={CACHE_FILE}")

# ====================== 缓存数据结构 ======================
# 添加全局变量用于缓存cookie和页面变量
cache_storage = {}

# ====================== 新增：缓存管理函数 ======================
def get_cache_key(mobile, brand):
    """生成缓存键，基于mobile和brand的组合"""
    # 如果brand为None，使用默认值
    brand_key = brand if brand is not None else 'default'
    return f"{mobile}_{brand_key}"

def get_cached_data(mobile, brand):
    """获取缓存的cookie_str和page_vars"""
    cache_key = get_cache_key(mobile, brand)
    if cache_key in cache_storage:
        cached_data = cache_storage[cache_key]
        if datetime.now() < cached_data['expiry_time']:
            myprint(f"缓存命中: mobile={mobile}, brand={brand}")
            return cached_data['cookie_str'], cached_data['page_vars']
        else:
            myprint(f"缓存已过期: mobile={mobile}, brand={brand}")
    else:
        myprint(f"缓存未找到: mobile={mobile}, brand={brand}")
    return None, None

# ====================== 新增：缓存文件管理函数 ======================
def save_cache_to_file():
    """将内存缓存保存到文件"""
    try:
        # 准备要保存的缓存数据
        cache_data = {}
        for cache_key, cached_data in cache_storage.items():
            # 只保存未过期的数据
            if datetime.now() < cached_data['expiry_time']:
                cache_data[cache_key] = {
                    'cookie_str': cached_data['cookie_str'],
                    'page_vars': cached_data['page_vars'],
                    'expiry_time': cached_data['expiry_time'].isoformat(),
                    'update_time': datetime.now().isoformat()  # 记录更新时间
                }
        
        # 保存到文件
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
        
        myprint(f"缓存数据已保存到文件: {CACHE_FILE}, 共保存 {len(cache_data)} 条记录")
        return True
    except Exception as e:
        myprint(f"保存缓存到文件失败: {str(e)}")
        return False

def load_cache_from_file():
    """从文件加载缓存数据到内存"""
    try:
        if not os.path.exists(CACHE_FILE):
            myprint(f"缓存文件不存在: {CACHE_FILE}")
            return False
        
        with open(CACHE_FILE, 'r', encoding='utf-8') as f:
            cache_data = json.load(f)
        
        loaded_count = 0
        current_time = datetime.now()
        
        for cache_key, data in cache_data.items():
            try:
                # 检查缓存是否在有效期内（最近3小时）
                update_time = datetime.fromisoformat(data['update_time'])
                expiry_hours = (current_time - update_time).total_seconds() / 3600
                
                if expiry_hours <= CACHE_EXPIRY_HOURS:
                    # 恢复缓存数据
                    cache_storage[cache_key] = {
                        'cookie_str': data['cookie_str'],
                        'page_vars': data['page_vars'],
                        'expiry_time': datetime.fromisoformat(data['expiry_time'])
                    }
                    loaded_count += 1
                else:
                    myprint(f"跳过过期缓存: {cache_key}, 已过期 {expiry_hours:.2f} 小时")
            except Exception as e:
                myprint(f"加载缓存记录失败 {cache_key}: {str(e)}")
                continue
        
        myprint(f"从文件加载缓存完成: 共加载 {loaded_count} 条有效记录")
        return True
    except Exception as e:
        myprint(f"从文件加载缓存失败: {str(e)}")
        return False

def update_cache(mobile, brand, cookie_str, page_vars, expiry_hours=None):
    """更新缓存数据（增加update_time字段）"""
    if expiry_hours is None:
        expiry_hours = CACHE_EXPIRY_HOURS
        
    cache_key = get_cache_key(mobile, brand)
    expiry_time = datetime.now() + timedelta(hours=expiry_hours)
    now = datetime.now()

    cache_storage[cache_key] = {
        'cookie_str': cookie_str,
        'page_vars': page_vars,
        'expiry_time': expiry_time,
        'update_time': now
    }
    myprint(f"缓存已更新: mobile={mobile}, brand={brand}, 过期时间={expiry_time}")
    
    # 同步保存到文件
    save_cache_to_file()

def get_cached_cookie(mobile, brand=None):
    """
    从缓存中取出与 mobile 匹配的最新一条 cookie_str，
    不再要求 brand 匹配。
    优先返回 update_time 最近且未过期的数据。
    """
    matched_entries = []

    for cache_key, cached_data in cache_storage.items():
        # 提取出 mobile 部分（key格式: mobile_brand）
        if cache_key.startswith(f"{mobile}_"):
            if datetime.now() < cached_data['expiry_time']:
                matched_entries.append(cached_data)

    if not matched_entries:
        myprint(f"未找到可用缓存: mobile={mobile}")
        return None

    # 根据 update_time 排序（没有该字段则使用 expiry_time 作为次级排序）
    matched_entries.sort(
        key=lambda d: d.get('update_time', d['expiry_time']),
        reverse=True
    )

    latest_cookie = matched_entries[0]['cookie_str']
    myprint(f"已获取mobile={mobile}的最新缓存cookie (update_time={matched_entries[0].get('update_time')})")
    return latest_cookie

def update_cookie_cache(mobile, cookie_str, expiry_hours=None):
    """更新cookie缓存 - 保持向后兼容性"""
    if expiry_hours is None:
        expiry_hours = CACHE_EXPIRY_HOURS
        
    # 使用默认brand更新缓存
    update_cache(mobile, None, cookie_str, {}, expiry_hours)

def clear_cache(mobile=None, brand=None):
    """清除缓存数据"""
    if mobile and brand:
        cache_key = get_cache_key(mobile, brand)
        if cache_key in cache_storage:
            del cache_storage[cache_key]
            myprint(f"已清除缓存: mobile={mobile}, brand={brand}")
    elif mobile:
        # 清除该mobile的所有brand缓存
        keys_to_remove = [key for key in cache_storage.keys() if key.startswith(f"{mobile}_")]
        for key in keys_to_remove:
            del cache_storage[key]
        myprint(f"已清除mobile={mobile}的所有缓存，共{len(keys_to_remove)}条")
    else:
        cache_storage.clear()
        myprint("已清除所有缓存")
    
    # 同步保存到文件
    save_cache_to_file()

def get_cache_info():
    """获取缓存信息"""
    total_count = len(cache_storage)
    valid_count = 0
    expired_count = 0
    
    for cache_key, data in cache_storage.items():
        if datetime.now() < data['expiry_time']:
            valid_count += 1
        else:
            expired_count += 1
    
    return {
        'total_count': total_count,
        'valid_count': valid_count,
        'expired_count': expired_count,
        'cache_keys': list(cache_storage.keys())
    }

# ====================== 新增：浏览器数据获取函数 ======================
def get_browser_data(mobile, url):
    """
    通过浏览器获取cookie_str和page_vars
    返回: (cookie_str, page_vars, driver, chrome_process)
    """
    myprint(f"通过浏览器获取数据: mobile={mobile}, url={url}")
    
    # 获取可用端口
    port = get_available_port()
    if not port:
        myprint("-- 错误: 无法找到可用端口，退出流程")
        return None, None, None, None
    
    # 检查用户数据目录是否被占用
    user_data_dir = f"c:/ucache/{mobile}"
    if is_chrome_with_user_data_running(user_data_dir):
        myprint(f"-- 用户数据目录 {user_data_dir} 已被占用，无法启动新Chrome实例")
        return None, None, None, None
    
    # 启动Chrome浏览器
    chrome_process = start_chrome(mobile, port)
    if not chrome_process:
        myprint("-- 无法启动Chrome，退出流程")
        return None, None, None, None
    
    try:
        # 通过端口连接Chrome
        chrome_options = Options()
        chrome_options.add_experimental_option("debuggerAddress", f"127.0.0.1:{port}")
        driver = webdriver.Chrome(options=chrome_options)
        myprint(f"-- WebDriver已连接到Chrome调试端口 {port}")

        myprint(f"访问页面: {url}")
        driver.get(url)
        
        # 智能等待页面加载
        smart_wait(driver)
        
        # 获取页面文本和cookies
        page_source = driver.page_source
        cookies = driver.get_cookies()
        cookie_str = "; ".join([f"{c['name']}={c['value']}" for c in cookies])

        # 提取页面变量
        page_vars = extract_init_page_variables(page_source)
        
        myprint("页面变量提取结果:")
        myprint(f"session_id: {page_vars['session_id']}")
        myprint(f"offer_listing_id: {page_vars['offer_listing_id']}")
        myprint(f"design_asin: {page_vars['design_asin']}")
        myprint(f"sender_name: {page_vars['sender_name']}")
        
        return cookie_str, page_vars, driver, chrome_process
        
    except Exception as e:
        myprint(f"获取浏览器数据失败: {str(e)}")
        # 清理资源
        try:
            if driver:
                driver.quit()
        except:
            pass
        close_chrome(chrome_process)
        return None, None, None, None

def close_browser_resources(driver, chrome_process):
    """关闭浏览器相关资源"""
    try:
        if driver:
            driver.quit()
            myprint("-- WebDriver已关闭")
    except:
        pass
    
    close_chrome(chrome_process)
    myprint("-- Chrome浏览器已关闭")

# ====================== 新增：缓存数据获取函数 ======================
def get_cached_or_fresh_data(mobile, amount, email, message, brand=None, force_refresh=False, quantity=1):
    """
    获取缓存数据或新鲜数据
    返回: (cookie_str, page_vars, response_text)
    """
    # 根据 brand 参数设置不同的 URL
    url_mapping = {
        'amazon': 'https://www.amazon.in/Amazon-Grey-mail-Gift-Card/dp/B018TV9HIM/',
        'apple': 'https://www.amazon.in/Apple-App-Store-3_model-Codes/dp/B0CSYJHSK9',
        'google': 'https://www.amazon.in/Google-Play-Cashback-Delivery-Redeemable/dp/B0DNJ3DJF3/'
    }
    
    # 获取对应的 URL，如果 brand 不在映射中则使用默认值
    url = url_mapping.get(brand, 'https://www.amazon.in/Amazon-Grey-mail-Gift-Card/dp/B018TV9HIM/')
    
    myprint(f"选择的品牌: {brand}, 对应的URL: {url}")
    
    # 检查缓存
    if not force_refresh:
        cookie_str, page_vars = get_cached_data(mobile, brand)
        if cookie_str and page_vars:
            myprint(f"使用缓存数据: mobile={mobile}, brand={brand}")
            # 对于缓存数据，我们不需要response_text，返回None
            return cookie_str, page_vars, None
    
    # 缓存不存在或强制刷新，从浏览器获取
    myprint(f"从浏览器获取新鲜数据: mobile={mobile}, brand={brand}")
    cookie_str, page_vars, driver, chrome_process = get_browser_data(mobile, url)
    
    if cookie_str and page_vars:
        # 更新缓存（使用mobile和brand组合作为key）
        update_cache(mobile, brand, cookie_str, page_vars)
        
        # 发送POST请求获取响应文本
        response_text = send_init_post_request(cookie_str, page_vars, amount, email, message, quantity)
        
        # 关闭浏览器资源
        close_browser_resources(driver, chrome_process)
        
        return cookie_str, page_vars, response_text
    else:
        # 获取失败，清理资源
        close_browser_resources(driver, chrome_process)
        return None, None, None

# ====================== 常量定义 ======================
POST_DATA_FORMAT_SECOND = "addressID=$$address_id&paymentInstrumentId=&hasWorkingJavascript=1&isClientTimeBased=1&pipelineType=Chewbacca&isBuyNow=1&referrer=billing&ref_=chk_billing_set_0"

POST_DATA_FORMAT_ORDER = "anti-csrftoken-a2z=$$anti-csrftoken-a2z&hasWorkingJavascript=1&placeYourOrder1=1"

POST_DATA_FORMAT_INIT = "pipelineType=Chewbacca&referrer=detail&isBuyNow=1&isEligibilityLogicDisabled=1&ref_=dp_mw_buy_now_chw&asin=$$designAsin&sessionID=$$sessionID&offeringID=$$offeringID&buyNow=1&registryID=&registryItemID=&quantity=$$quantity&rebateId=&assignCart=1&gc-data-pipelineType=order&gc-data-type=Email&gc-data-cssGetTime=-1&gc-data-cssPutTime=-1&gc-data-useSessionCart=0&gc-data=1&li=&ls=&submit.gc-buy-now=&utf8=%E2%9C%93&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5Bamount%5D%5BdisplayString%5D=&gcType=Email&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5Btype%5D=EMAIL&gcDesignName=a_generic_grey_in_noto_email_in&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BdesignName%5D=a_generic_grey_in_noto_email_in&designAsin=$$designAsin&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BdesignAsin%5D=$$designAsin&gcSubType=DESIGNS&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BsubType%5D=DESIGNS&designImageUrl=https%3A%2F%2Fm.media-amazon.com%2Fimages%2FI%2F41bP33iBpIL.jpg&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BdesignImageUrl%5D=https%3A%2F%2Fm.media-amazon.com%2Fimages%2FI%2F41bP33iBpIL.jpg&customerImageUrl=&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BcustomImageInput%5D%5BcustomerImageUrl%5D=&customerImageCustomization=&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BcustomImageInput%5D%5BcustomerImageCustomization%5D=&customerVideoUrl=&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BcustomVideoInput%5D%5BcustomerVideoUrl%5D=&customerVideoPosterUrl=&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BcustomVideoInput%5D%5BcustomerVideoPosterUrl%5D=&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5Bamount%5D%5BcurrencyCode%5D=INR&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5Bamount%5D%5Bamount%5D=$$amount&amount=$$amount&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5Bmessage%5D=$$message&message=$$message&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5Bfrom%5D=$$senderName&from=$$senderName&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BdeliveryDate%5D=&date=&items%5B0.base%5D%5BadditionalParameters%5D%5BgiftCardMetadata%5D%5BrecipientContactInformation%5D%5B0%5D=$$email&emails=$$email"

PROCESS_PAY_URL_TEMPLATE = "https://pay.amazon.in/process-payment?clientId=AmazonRetail%3AChewbacca&purchaseId=$$purchase_id&callbackUrl=https%3A%2F%2Fwww.amazon.in%2Fgp%2Fbuy%2Fthankyou%2Fhandlers%2Fdisplay.html%3FapxRedirectionsComplete%3D1%26ref_%3Dchk_typ_mfa%26purchaseId%3D$$purchase_id"

# 新增的请求头模板
HEADERS_TEMPLATE_ORDER = """
cache-control: max-age=0
device-memory: 8
sec-ch-device-memory: 8
dpr: 1
sec-ch-dpr: 1
viewport-width: 414
sec-ch-viewport-width: 414
rtt: 400
downlink: 1.3
ect: 3g
origin: https://www.amazon.in
content-type: application/x-www-form-urlencoded
upgrade-insecure-requests: 1
user-agent: Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1
accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7
sec-fetch-site: same-origin
sec-fetch-mode: navigate
sec-fetch-user: ?1
sec-fetch-dest: document
referer: https://www.amazon.in/gp/buy/spc/handlers/display.html?hasWorkingJavascript=1
accept-language: zh-CN,zh;q=0.9
cookie: $$cookie
priority: u=0, i
"""

PROCESS_PAY_HEADERS_TEMPLATE = """
cache-control: max-age=0
upgrade-insecure-requests: 1
user-agent: Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1
accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7
sec-fetch-site: same-site
sec-fetch-mode: navigate
sec-fetch-user: ?1
sec-fetch-dest: document
referer: https://www.amazon.in/
accept-language: zh-CN,zh;q=0.9
cookie: $$cookie
priority: u=0, i
"""

def get_available_port(min_port=7000, max_port=9999, max_retries=10):
    """
    获取可用的随机端口
    """
    for attempt in range(max_retries):
        port = random.randint(min_port, max_port)
        
        # 检查端口是否被占用
        if not is_chrome_running_on_port('127.0.0.1', port):
            myprint(f"-- 找到可用端口: {port}")
            return port
        else:
            myprint(f"-- 端口 {port} 已被占用，尝试下一个端口...")
    
    myprint(f"-- 错误: 在 {max_retries} 次尝试后未找到可用端口")
    return None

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
        myprint(f"-- 检查端口 {host}:{port} 时出错: {e}")
        return False

def is_chrome_with_user_data_running(user_data_dir):
    """
    检查是否有使用指定用户数据目录的Chrome进程在运行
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
                        myprint(f"-- 发现使用用户数据目录 {user_data_dir} 的Chrome进程 (PID: {proc.info['pid']})")
                        return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
                
        return False
    except Exception as e:
        myprint(f"-- 检查Chrome进程时出错: {e}")
        return False

# ====================== 启动和关闭Chrome ======================
def start_chrome(mobile, port):
    """
    启动Chrome浏览器并返回进程对象
    """
    chrome_cmd = [
        "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
        f"--remote-debugging-port={port}",
        f"--user-data-dir=c:/ucache/{mobile}",
        "--user-agent=Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.0 Mobile/15E148 Safari/604.1",
        "--window-size=375,812"
    ]
    
    try:
        myprint(f"-- 启动Chrome浏览器 (端口: {port})...")
        chrome_process = subprocess.Popen(
            chrome_cmd,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
        )
        myprint(f"-- Chrome已启动 (PID: {chrome_process.pid}, 端口: {port})")
        # 等待浏览器初始化
        time.sleep(3)
        return chrome_process
    except Exception as e:
        myprint(f"-- 启动Chrome失败: {e}")
        return None

def close_chrome(chrome_process):
    """
    关闭Chrome浏览器及其所有子进程
    """
    if not chrome_process:
        myprint("-- 没有有效的Chrome进程可关闭")
        return
    
    try:
        myprint("-- 关闭Chrome浏览器...")
        parent = psutil.Process(chrome_process.pid)
        children = parent.children(recursive=True)
        
        # 先终止子进程
        for child in children:
            try:
                child.terminate()
            except psutil.NoSuchProcess:
                pass
        
        # 等待子进程退出
        gone, alive = psutil.wait_procs(children, timeout=3)
        
        # 强制终止剩余进程
        for p in alive:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        
        # 终止主进程
        try:
            parent.terminate()
            parent.wait(3)
            myprint("-- Chrome浏览器已关闭")
        except psutil.NoSuchProcess:
            myprint("-- Chrome进程已终止")
    except Exception as e:
        myprint(f"-- 关闭过程中出错: {e}")

# ====================== 工具函数 ======================
def random_delay(min_ms, max_ms):
    return random.uniform(min_ms / 1000, max_ms / 1000)

def ensure_in_viewport(driver, element):
    driver.execute_script(
        "arguments[0].scrollIntoView({behavior: 'smooth', block: 'center', inline: 'center'});",
        element
    )
    time.sleep(random_delay(300, 700))

def human_move_to_element(driver, element):
    """更安全的模拟人类鼠标移动到元素"""
    ensure_in_viewport(driver, element)

    # 防止元素在视口外
    driver.execute_script("""
        var rect = arguments[0].getBoundingClientRect();
        if (rect.bottom < 0 || rect.top > window.innerHeight ||
            rect.right < 0 || rect.left > window.innerWidth) {
            throw new Error("Element not in viewport");
        }
    """, element)

    try:
        actions = ActionChains(driver)
        actions.move_to_element(element).perform()
        time.sleep(random_delay(200, 500))

        for _ in range(2):  # 模拟轻微移动
            offset_x = random.randint(-3, 3)
            offset_y = random.randint(-3, 3)
            actions.move_by_offset(offset_x, offset_y).perform()
            time.sleep(random_delay(50, 120))

    except WebDriverException as e:
        myprint("模拟鼠标移动失败，降级为 JS 滚动")
        driver.execute_script("arguments[0].scrollIntoView({behavior: 'auto', block: 'center'});", element)
        time.sleep(random_delay(200, 400))

def human_click(driver, element, element_xpath=None):
    try:
        ensure_in_viewport(driver, element)
        human_move_to_element(driver, element)
        element.click()
    except StaleElementReferenceException:
        myprint("元素过期，重新定位...")
        if element_xpath:
            element = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, element_xpath)))
            ensure_in_viewport(driver, element)
            human_move_to_element(driver, element)
            element.click()
        else:
            raise
    except WebDriverException as e:
        if "element click intercepted" in str(e).lower():
            myprint("点击被拦截，使用JS点击...")
            driver.execute_script("arguments[0].click();", element)
        else:
            raise

    time.sleep(random_delay(500, 1500))

def human_type(element, text):
    for char in text:
        element.send_keys(char)
        time.sleep(random_delay(50, 200))
        if random.random() < 0.1:
            time.sleep(random_delay(100, 500))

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
    time.sleep(random_delay(2000, 5000))

def encode_string(input_str):    
    # 进行URL编码
    encoded_str = urllib.parse.quote(input_str, safe='')
    
    return encoded_str

def extract_address_id(response_text):
    """从响应文本中提取addressID参数值"""
    pattern = r'name="addressID"\s+value="([^"]+)"'
    match = re.search(pattern, response_text)
    if match:
        return match.group(1)
    return None

def send_status_update(mobile, status):
    """发送状态更新请求到指定接口"""
    try:
        auth_token = CONFIG['auth_token']
        if not auth_token:
            myprint(f"警告: 未找到auth_token配置，无法发送状态更新")
            return False
        
        url = f"http://localhost:5050/amazon/update-status?mobile={mobile}&status={status}&token={auth_token}"
        myprint(f"发送状态更新请求: {url}")
        
        response = requests.get(url, timeout=10, verify=False)
        
        if response.status_code == 200:
            myprint(f"状态更新成功: mobile={mobile}, status={status}")
            return True
        else:
            myprint(f"状态更新失败: 状态码={response.status_code}, 响应={response.text}")
            return False
            
    except Exception as e:
        myprint(f"发送状态更新请求异常: {str(e)}")
        return False

# ====================== 新增：通知函数 ======================
def send_login_notification(mobile, brand):
    """
    发送登录通知到指定接口
    """
    try:
        # 首先检测目录是否存在login-service.exe文件
        if not os.path.exists('login-service.exe'):
            myprint(f"登录通知发送失败: login-service.exe 文件不存在")
            return False

        url = "http://localhost:5010/amazon/notify-login"
        params = {
            'mobile': mobile,
            'brand': brand if brand else 'default'
        }
        
        myprint(f"发送登录通知: {url}?mobile={params['mobile']}&brand={params['brand']}")
        
        response = requests.get(url, params=params, timeout=10, verify=False)
        
        if response.status_code == 200:
            myprint(f"登录通知发送成功: mobile={mobile}, brand={brand}")
            return True
        else:
            myprint(f"登录通知发送失败: 状态码={response.status_code}, 响应={response.text}")
            return False
            
    except Exception as e:
        myprint(f"发送登录通知异常: {str(e)}")
        return False

# ====================== 新增：状态管理函数 ======================
def send_status_updates(mobile, status, brand=None):
    """
    发送状态更新和登录通知的封装函数
    """
    # 发送状态更新到原有接口
    status_update_result = send_status_update(mobile, status)
    
    # 发送登录通知到新接口
    login_notify_result = send_login_notification(mobile, brand)
    
    return {
        'status_update': status_update_result,
        'login_notify': login_notify_result
    }

def check_extraction_result(results):
    """
    检查提取结果，如果任意一项purchase_id、apx_upi_value、ppw_widget_state、anti_csrf_token为空，则返回false，否则返回true
    """
    required_fields = ["purchase_id", "apx_upi_value", "ppw_widget_state", "anti_csrf_token"]
    
    for field in required_fields:
        if not results.get(field):
            myprint(f"字段检查失败: {field} 为空")
            return False
    
    myprint("所有必需字段检查通过")
    return True

# ====================== 新增函数：获取cookie ======================
def get_cookie_from_browser(mobile):
    """通过浏览器获取cookie"""
    # 获取可用端口
    port = get_available_port()
    if not port:
        myprint("-- 错误: 无法找到可用端口，退出流程")
        return None
    
    # 检查用户数据目录是否被占用
    user_data_dir = f"c:/ucache/{mobile}"
    if is_chrome_with_user_data_running(user_data_dir):
        myprint(f"-- 用户数据目录 {user_data_dir} 已被占用，无法启动新Chrome实例")
        return None
    
    chrome_process = start_chrome(mobile, port)
    if not chrome_process:
        myprint("-- 无法启动Chrome，退出流程")
        return None
    
    try:
        # 通过端口连接Chrome
        chrome_options = Options()
        chrome_options.add_experimental_option("debuggerAddress", f"127.0.0.1:{port}")
        driver = webdriver.Chrome(options=chrome_options)
        myprint(f"-- WebDriver已连接到Chrome调试端口 {port}")

        myprint("访问亚马逊礼品卡页面")
        url = 'https://www.amazon.in/Amazon-Grey-mail-Gift-Card/dp/B018TV9HIM/'
        driver.get(url)
        
        # 智能等待页面加载
        smart_wait(driver)
        
        # 获取cookies
        cookies = driver.get_cookies()
        cookie_str = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
        
        # 更新缓存
        update_cookie_cache(mobile, cookie_str)
        
        return cookie_str
    except Exception as e:
        myprint(f"获取cookie失败: {str(e)}")
        return None
    finally:
        try:
            if driver:
                driver.quit()
                myprint("-- WebDriver已关闭")
        except:
            pass
        close_chrome(chrome_process)

# ====================== 页面交互函数 ======================
def extract_init_page_variables(page_source):
    """从页面源码中提取所需的变量"""
    variables = {
        "session_id": "",
        "offer_listing_id": "",
        "design_asin": "",
        "sender_name": ""
    }
    
    # 提取 verificationSessionID (session_id)
    session_id_match = re.search(r'name="verificationSessionID"\s+value="([^"]+)"', page_source)
    if session_id_match:
        variables["session_id"] = session_id_match.group(1)
    
    # 提取 oid (offer_listing_id)
    offer_listing_id_match = re.search(r'name="oid"\s+value="([^"]+)"', page_source)
    if offer_listing_id_match:
        variables["offer_listing_id"] = offer_listing_id_match.group(1)
    
    # 提取 items[0.base][asin] (design_asin)
    design_asin_match = re.search(r'name="items\[0\.base\]\[asin\]"\s+value="([^"]+)"', page_source)
    if design_asin_match:
        variables["design_asin"] = design_asin_match.group(1)
    
    # 提取 senderName
    sender_name_match = re.search(r'"senderName":"([^"]+)"', page_source)
    if sender_name_match:
        variables["sender_name"] = sender_name_match.group(1)
    
    return variables

def build_init_http_headers(cookie_str):
    """构建HTTP请求头部"""
    headers_template = """
    cache-control: max-age=0
    origin: https://www.amazon.in
    sec-ch-ua-platform: "Windows"
    viewport-width: 500
    device-memory: 8
    sec-ch-dpr: 1
    sec-ch-ua: "Not)A;Brand";v="8", "Chromium";v="138", "Google Chrome";v="138"
    sec-ch-ua-mobile: ?0
    accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7
    content-type: application/x-www-form-urlencoded
    sec-ch-viewport-width: 500
    downlink: 1.5
    ect: 3g
    upgrade-insecure-requests: 1
    sec-ch-device-memory: 8
    dpr: 1
    user-agent: Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.0 Mobile/15E148 Safari/604.1
    rtt: 400
    sec-ch-ua-platform-version: ""
    sec-fetch-site: same-origin
    sec-fetch-mode: navigate
    sec-fetch-dest: empty
    referer: https://www.amazon.in/Amazon-Grey-mail-Gift-Card/dp/B018TV9HIM/
    accept-language: zh-CN,zh;q=0.9
    cookie: $$cookie
    priority: u=0, i
    """
    
    headers = {}
    for line in headers_template.strip().split("\n"):
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip()] = value.strip()
    
    headers['cookie'] = headers['cookie'].replace("$$cookie", cookie_str)
    return headers

def build_init_post_data(variables, amount, email, message=None, quantity=1):
    """构建POST请求数据"""
    post_data = POST_DATA_FORMAT_INIT
    post_data = post_data.replace("$$designAsin", variables["design_asin"])
    post_data = post_data.replace("$$sessionID", variables["session_id"])
    post_data = post_data.replace("$$offeringID", variables["offer_listing_id"])
    post_data = post_data.replace("$$email", encode_string(email))
    post_data = post_data.replace("$$amount", str(amount))
    post_data = post_data.replace("$$senderName", variables["sender_name"])
    post_data = post_data.replace("$$quantity", str(quantity))  # 新增：替换quantity参数

    # 处理message参数
    if message:
        # 将空格替换为+，其他字符进行URL编码
        processed_message = message.replace(' ', '+')
        # 对除了+之外的其他字符进行URL编码
        encoded_message = ''.join(
            char if char == '+' else urllib.parse.quote(char, safe='')
            for char in processed_message
        )
    else:
        # 默认消息
        encoded_message = "Hope+you+enjoy+this+gift+card%21"

    post_data = post_data.replace("$$message", encoded_message)
    return post_data

def perform_gift_card_purchase(amount, email="overnice2025@gmail.com", mobile="dong2", brand=None, message=None, force_refresh=False, quantity=1):
    """执行礼品卡购买流程 - 重构版（使用缓存优化）"""
    # 设置当前mobile到myprint函数
    myprint.current_mobile = mobile
    
    myprint(f"开始礼品卡购买流程: 金额={amount} INR, 邮箱={email}, mobile={mobile}, 品牌={brand}, 数量={quantity}")
    
    # 获取缓存数据或新鲜数据
    cookie_str, page_vars, response_text = get_cached_or_fresh_data(mobile, amount, email, message, brand, force_refresh, quantity)
    
    if not cookie_str or not page_vars:
        myprint("-- 获取cookie_str或page_vars失败，退出流程")
        return None, None, None
    
    # 如果是从缓存获取的数据但没有response_text，需要发送POST请求获取
    if not response_text:
        myprint("从缓存获取数据，发送POST请求获取response_text")
        response_text = send_init_post_request(cookie_str, page_vars, amount, email, message, quantity)
        if not response_text:
            myprint("-- 获取response_text失败，退出流程")
            return None, None, None
    
    # 返回页面源码、cookie_str和HTTP响应文本
    # 注意：这里page_source返回None，因为缓存情况下我们没有实际的页面源码
    return None, cookie_str, response_text

# ====================== 数据处理函数 ======================
def extract_page_fields(page_source, pay='phonepe'):
    """从页面源码中提取关键字段"""
    results = {
        "purchase_id": None,
        "apx_upi_value": None,
        "ppw_widget_state": None,
        "anti_csrf_token": None,
        "total_balance": None
    }
    
    # 1. 提取purchaseId
    purchase_id_pattern = r"\"purchaseId\":\"(\d{3}-\d{7}-\d{7})\""
    purchase_id_match = re.search(purchase_id_pattern, page_source)
    if purchase_id_match:
        results["purchase_id"] = purchase_id_match.group(1)
    
    # 2. 根据pay参数提取不同的apx_upi字段
    # 先找到 upiP2MIntentInstrumentRowSelectionValuesMap 对象
    upi_map_pattern = r'"upiP2MIntentInstrumentRowSelectionValuesMap":\{(.*?)\}'
    upi_map_match = re.search(upi_map_pattern, page_source)
    
    if upi_map_match:
        upi_map_content = upi_map_match.group(1)
        myprint(f"找到upiP2MIntentInstrumentRowSelectionValuesMap内容: {upi_map_content[:200]}...")  # 打印前200字符用于调试
        
        # 根据pay参数提取对应的字段值
        if pay == 'paytm':
            apx_upi_pattern = r'"apx_upi_p2m_intent_paytm":"([^"]+)"'
        else:  # phonepe 或默认值
            apx_upi_pattern = r'"apx_upi_p2m_intent_phonepe":"([^"]+)"'
        
        apx_upi_match = re.search(apx_upi_pattern, upi_map_content)
        if apx_upi_match:
            apx_upi_value = apx_upi_match.group(1)
            results["apx_upi_value"] = encode_string(apx_upi_value.replace(r'\u0026', '&'))
            myprint(f"成功提取apx_upi_value: {results['apx_upi_value']}")
        else:
            myprint(f"在upiP2MIntentInstrumentRowSelectionValuesMap中未找到对应的apx_upi字段: pay={pay}")
            # 打印所有可用的字段用于调试
            all_fields = re.findall(r'"apx_upi_p2m_intent_([^"]+)":"[^"]+"', upi_map_content)
            myprint(f"可用的apx_upi字段: {all_fields}")
    else:
        myprint("未找到upiP2MIntentInstrumentRowSelectionValuesMap对象")

    # 3. 提取ppw-widgetState字段
    ppw_widget_pattern = r'name="ppw-widgetState"\s+value="([^"]+)"'
    ppw_widget_match = re.search(ppw_widget_pattern, page_source)
    if ppw_widget_match:
        results["ppw_widget_state"] = ppw_widget_match.group(1)
    
    # 4. 提取anti-csrftoken-a2z字段
    anti_csrf_pattern = r'<meta\s+name="anti-csrftoken-a2z"\s+content="([^"]+)"'
    anti_csrf_match = re.search(anti_csrf_pattern, page_source)
    if anti_csrf_match:
        results["anti_csrf_token"] = anti_csrf_match.group(1)

    # 5. 提取orderTotalBalance字段
    total_balance_pattern = r'"([^"]*instrumentOrderTotalBalance)"'
    total_balance_match = re.search(total_balance_pattern, page_source)
    if total_balance_match:
        results["total_balance"] = total_balance_match.group(1)
    
    return results

def print_extraction_results(results):
    """格式化输出提取结果"""
    myprint("\n===== 页面字段提取结果 =====")
    
    # 输出purchaseId
    if results["purchase_id"]:
        myprint(f"1. purchaseId: {results['purchase_id']}")
    else:
        myprint("1. purchaseId: 未找到")
    
    # 输出apx_upi相关字段
    myprint("\n2. apx_upi_p2m_intent_phonepe:")
    if results["apx_upi_value"]:
        myprint(f"   - 值: {results['apx_upi_value']}")
    else:
        myprint("   - 未找到该字段")
    
    # 输出ppw-widgetState
    myprint("\n3. ppw-widgetState:")
    if results["ppw_widget_state"]:
        myprint(f"   - 值: {results['ppw_widget_state']}")
        myprint(f"   - 长度: {len(results['ppw_widget_state'])} 字符")
    else:
        myprint("   - 未找到该字段")
    
    # 输出anti-csrftoken-a2z
    myprint("\n4. anti-csrftoken-a2z:")
    if results["anti_csrf_token"]:
        myprint(f"   - 值: {results['anti_csrf_token']}")
        myprint(f"   - 长度: {len(results['anti_csrf_token'])} 字符")
    else:
        myprint("   - 未找到该字段")
    
    myprint("=" * 40)

def convert_var_name(var_name):
    """转换变量名为字典键格式"""
    if var_name.startswith('$$'):
        var_name = var_name[2:]
    var_name = var_name.replace('-', '_')
    
    new_chars = []
    for i, char in enumerate(var_name):
        if char.isupper():
            if i > 0 and var_name[i-1] != '_':
                new_chars.append('_')
            new_chars.append(char.lower())
        else:
            new_chars.append(char)
    
    return ''.join(new_chars)

def replace_variables(original_str, variables_dict):
    """替换格式字符串中的变量"""
    pattern = r'\$\$[a-zA-Z0-9_-]+'
    matches = set(re.findall(pattern, original_str))
    
    result_str = original_str
    for match in matches:
        dict_key = convert_var_name(match)
        value = variables_dict.get(dict_key, '')
        result_str = result_str.replace(match, value)
    
    return result_str

def extract_fields_from_response(response_text):
    """从第二个POST请求的响应中提取所需字段"""
    fields = {
        "anti-csrftoken-a2z": None,
        "purchase_total": None,
        "purchase_customer_id": None,
        "scope_id": None,
        "selected_payment_paystation_id": None,
        "dup_order_check_args": None
    }
    
    # 1. 提取csrfToken
    csrf_token_pattern = r'name="anti-csrftoken-a2z"\s+value="([^"]+)"'
    match = re.search(csrf_token_pattern, response_text)
    if match:
        fields["anti-csrftoken-a2z"] = match.group(1)
    
    # 2. 提取purchaseTotal
    purchase_total_pattern = r'name="purchaseTotal"\s+value="([^"]+)"'
    match = re.search(purchase_total_pattern, response_text)
    if match:
        fields["purchase_total"] = match.group(1)
    
    # 3. 提取purchaseCustomerId
    purchase_customer_id_pattern = r'name="purchaseCustomerId"\s+value="([^"]+)"'
    match = re.search(purchase_customer_id_pattern, response_text)
    if match:
        fields["purchase_customer_id"] = match.group(1)
    
    # 4. 提取scopeId
    scope_id_pattern = r'name="scopeId"\s+value="([^"]+)"'
    match = re.search(scope_id_pattern, response_text)
    if match:
        fields["scope_id"] = match.group(1)
    
    # 5. 提取selectedPaymentPaystationId
    selected_payment_pattern = r'name="selectedPaymentPaystationId"\s+value="([^"]+)"'
    match = re.search(selected_payment_pattern, response_text)
    if match:
        fields["selected_payment_paystation_id"] = match.group(1)
    
    # 6. 提取dupOrderCheckArgs
    dup_order_pattern = r'name="dupOrderCheckArgs"\s+value="([^"]+)"'
    match = re.search(dup_order_pattern, response_text)
    if match:
        fields["dup_order_check_args"] = match.group(1)
    
    return fields

# 修改为根据pay参数动态选择
def get_post_data_format_first(pay):
    """根据pay参数返回对应的POST_DATA_FORMAT_FIRST"""
    if pay == 'paytm':
        return "ppw-widgetState=$$ppw-widgetState&ie=UTF-8&ppw-instrumentRowSelection=$$apx_upi_value&ppw-bankSelection_dropdown=&$$total_balance=%7B+%22CashOnDelivery%22+%3A+7+%7D&hasWorkingJavascript=1&ppw-jsEnabled=true&ppw-widgetEvent%3ASetPaymentPlanSelectContinueEvent=&ppw-upiIntentAppName=apx_upi_p2m_intent_paytm&ppw-upiIntentAppPackageName=paytmmp&isAsync=1&isClientTimeBased=1&pipelineType=Chewbacca&isBuyNow=1&referrer=pay"
    else:  # phonepe 或默认值
        return "ppw-widgetState=$$ppw-widgetState&ie=UTF-8&ppw-instrumentRowSelection=$$apx_upi_value&ppw-bankSelection_dropdown=&$$total_balance=%7B+%22CashOnDelivery%22+%3A+7+%7D&hasWorkingJavascript=1&ppw-jsEnabled=true&ppw-widgetEvent%3ASetPaymentPlanSelectContinueEvent=&ppw-upiIntentAppName=apx_upi_p2m_intent_phonepe&ppw-upiIntentAppPackageName=phonepe&isAsync=1&isClientTimeBased=1&pipelineType=Chewbacca&isBuyNow=1&referrer=pay"

def build_headers_for_order(cookie_str):
    """构建下单请求的HTTP头部"""
    # 替换模板中的变量
    headers_str = HEADERS_TEMPLATE_ORDER.replace("$$cookie", cookie_str)
    
    # 转换为字典格式
    headers = {}
    for line in headers_str.strip().split("\n"):
        if ":" in line:
            key, value = line.strip().split(":", 1)
            headers[key.strip()] = value.strip()
    
    return headers

# ====================== HTTP请求函数（支持代理） ======================
def build_headers(anti_csrf_token, cookie_str, referer=None):
    """构建HTTP请求头部"""
    headers_template = """
    viewport-width: 414
    device-memory: 8
    sec-ch-dpr: 2
    anti-csrftoken-a2z: $$anti-csrftoken-a2z
    x-requested-with: XMLHttpRequest
    accept: text/plain, */*; q=0.01
    content-type: application/x-www-form-urlencoded; charset=UTF-8;
    sec-ch-viewport-width: 414
    x-amz-checkout-transition: ajax
    downlink: 1.25
    x-amzn-tiertwo: yes
    ect: 3g
    sec-ch-device-memory: 8
    dpr: 2
    user-agent: Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1
    rtt: 350
    origin: https://www.amazon.in
    sec-fetch-site: same-origin
    sec-fetch-mode: cors
    sec-fetch-dest: empty
    referer: $$referer
    accept-language: zh-CN,zh;q=0.9
    cookie: $$cookie
    priority: u=1, i
    """
    
    # 默认referer
    default_referer = "https://www.amazon.in/gp/buy/payselect/handlers/display.html?_from=cheetah"
    referer_value = referer if referer else default_referer
    
    # 替换模板中的变量
    headers_str = headers_template.replace(
        "$$anti-csrftoken-a2z", anti_csrf_token or ""
    ).replace(
        "$$cookie", cookie_str
    ).replace(
        "$$referer", referer_value
    )
    
    # 转换为字典格式
    headers = {}
    for line in headers_str.strip().split("\n"):
        if ":" in line:
            key, value = line.strip().split(":", 1)
            headers[key.strip()] = value.strip()
    
    return headers

def send_post_request(url, headers, post_data, proxy_str=None):
    """发送POST请求并返回响应 - 支持代理"""
    myprint(f"\n准备发送POST请求到: {url}")
    myprint("请求头部:")
    for key, value in headers.items():
        myprint(f"  {key}: {value}")
    
    myprint(f"\n请求数据: {post_data}")
    
    try:
        kwargs = {
            "headers": headers,
            "data": post_data,
            "timeout": 30,
            "verify": False  # 跳过SSL证书验证
        }
        
        response = send_request_with_proxy(url, 'POST', proxy_str, **kwargs)
        
        myprint("\n===== 请求结果 =====")
        myprint(f"状态码: {response.status_code}")
        myprint(f"响应内容长度: {len(response.text)} 字节")
        
        return response
        
    except Exception as e:
        myprint(f"请求失败: {str(e)}")
        return None

def send_init_post_request(cookie_str, page_vars, amount, email="overnice2025@gmail.com", message=None, quantity=1, proxy_str=None):
    """发送初始化POST请求 - 支持代理"""
    try:
        # 构建HTTP头部
        headers = build_init_http_headers(cookie_str)
        
        # 构建POST数据
        post_data = build_init_post_data(page_vars, amount, email, message, quantity)
        
        # 发送POST请求
        post_url = "https://www.amazon.in/checkout/entry/buynow"
        myprint("发送初始化POST请求...")
        
        response = send_post_request(post_url, headers, post_data, proxy_str)
        
        myprint(f"响应状态码: {response.status_code}, 内容长度: {len(response.text)}")
        
        return response.text
        
    except Exception as e:
        myprint(f"初始化POST请求失败: {str(e)}")
        return None

# 修改 send_first_post_request 函数，增加 pay 参数
def send_first_post_request(extracted_fields, cookie_str, mobile, amount, email, pay='phonepe', proxy_str=None):
    """发送第一个POST请求 - 支持代理"""
    if not extracted_fields["anti_csrf_token"] or not cookie_str:
        myprint_all("\n无法发送第一个POST请求：缺少必要的anti_csrf_token或cookie_str")
        return None
    
    headers = build_headers(
        anti_csrf_token=extracted_fields["anti_csrf_token"],
        cookie_str=cookie_str
    )
    
    post_url = f"https://www.amazon.in/checkout/p/p-{extracted_fields['purchase_id']}/pay/continue?referrer=pay"
    
    # 根据pay参数选择对应的POST数据格式
    post_data_format = get_post_data_format_first(pay)
    post_data = replace_variables(post_data_format, extracted_fields)
    
    time.sleep(random_delay(1000, 1500))
    
    response = send_post_request(
        url=post_url,
        headers=headers,
        post_data=post_data,
        proxy_str=proxy_str
    )
    
    # 记录成功状态
    if response and response.status_code == 200:
        log_success(mobile, amount, email, "send_first_post_request", "success")
    
    return response

def send_second_post_request(extracted_fields, cookie_str, first_response, mobile, amount, email, proxy_str=None):
    """发送第二个POST请求 - 支持代理"""
    if not extracted_fields["purchase_id"]:
        myprint_all("\n无法发送第二个POST请求：缺少purchase_id")
        return None

    # 提取addressID
    address_id = extract_address_id(first_response.text)
    if not address_id:
        myprint_all("\n无法发送第二个POST请求：未找到addressID")
        return None
    
    myprint(f"\n提取的addressID: {address_id}")
    
    # 准备请求数据
    post_data = POST_DATA_FORMAT_SECOND
    post_data = post_data.replace("$$address_id", address_id)
    
    # 构建URL
    url = f"https://www.amazon.in/checkout/p/p-{extracted_fields['purchase_id']}/address/billtodestination?referrer=billing&ref_=chk_billing_set_0"
    
    # 构建headers
    headers = build_headers(
        anti_csrf_token=extracted_fields["anti_csrf_token"],
        cookie_str=cookie_str,
        referer=f"https://www.amazon.in/checkout/p/p-{extracted_fields['purchase_id']}/billing?pipelineType=Chewbacca&isBuyNow=1&hasWorkingJavascript=1"
    )
    
    time.sleep(random_delay(1000, 1500))
    response = send_post_request(url, headers, post_data, proxy_str)
    
    # 记录成功状态
    if response and response.status_code == 200:
        log_success(mobile, amount, email, "send_second_post_request", "success")
    
    return response

def send_place_order_request(extracted_fields, cookie_str, fields_from_second, mobile, amount, email, proxy_str=None):
    """发送下单请求 - 支持代理"""
    # 构建POST数据
    post_data = POST_DATA_FORMAT_ORDER
    post_data = post_data.replace("$$anti-csrftoken-a2z", encode_string(fields_from_second["anti-csrftoken-a2z"]))
    post_data = post_data.replace("$$purchase_id", extracted_fields["purchase_id"])
    
    # 替换从第二个响应中提取的字段
    for key, value in fields_from_second.items():
        if value is not None:
            post_data = post_data.replace(f"$${key}", encode_string(value))
    
    # 构建URL
    url = f"https://www.amazon.in/checkout/p/p-{extracted_fields['purchase_id']}/spc/place-order?pipelineType=Chewbacca&isBuyNow=1&referrer=spc&ref_=chk_spc_chw_placeOrder"
    
    # 构建headers
    headers = build_headers_for_order(cookie_str)
    
    time.sleep(random_delay(1000, 1500))
    response = send_post_request(url, headers, post_data, proxy_str)
    
    # 记录成功状态
    if response and response.status_code == 200:
        log_success(mobile, amount, email, "send_place_order_request", "success")
    
    # 检查响应头中的Location字段
    if response:
        location_header = response.headers.get('Location')
        if location_header:
            myprint(f"\n===== Location 重定向地址 =====")
            myprint(f"Location: {location_header}")
            myprint("=" * 40)
        else:
            myprint("\n响应头中没有找到Location字段")
    
    return response

def build_process_pay_headers(cookie_str):
    """构建process pay请求的HTTP头部"""
    # 替换模板中的变量
    headers_str = PROCESS_PAY_HEADERS_TEMPLATE.replace("$$cookie", cookie_str)
    
    # 转换为字典格式
    headers = {}
    for line in headers_str.strip().split("\n"):
        if ":" in line:
            key, value = line.strip().split(":", 1)
            headers[key.strip()] = value.strip()
    
    return headers

def send_process_pay_request(purchase_id, cookie_str, mobile, amount, email, proxy_str=None):
    """发送process pay请求并提取appIntentRedirectUrl和req_id - 支持代理"""
    # 构建URL
    url = PROCESS_PAY_URL_TEMPLATE.replace("$$purchase_id", purchase_id)
    
    # 构建请求头
    headers = build_process_pay_headers(cookie_str)
    
    myprint(f"\n准备发送process pay请求到: {url}")
    myprint("请求头部:")
    for key, value in headers.items():
        myprint(f"  {key}: {value}")
    
    try:
        kwargs = {
            "headers": headers,
            "timeout": 30,
            "verify": False  # 跳过SSL证书验证
        }
        
        response = send_request_with_proxy(url, 'GET', proxy_str, **kwargs)
        
        myprint("\n===== process pay请求结果 =====")
        myprint(f"状态码: {response.status_code}")
        myprint(f"响应内容长度: {len(response.text)} 字节")
        
        # 记录成功状态
        if response and response.status_code == 200:
            log_success(mobile, amount, email, "send_process_pay_request", "success")
        
        # 处理响应文本
        req_id = None
        if response.status_code == 200:
            # 提取aipsRequestId的值
            aips_request_id_pattern = r'<input type="hidden" name="aipsRequestId" value="([^"]+)" id="aipsRequestId"/>'
            aips_request_id_match = re.search(aips_request_id_pattern, response.text)
            if aips_request_id_match:
                req_id = aips_request_id_match.group(1)
                myprint(f"\n===== 提取的aipsRequestId =====")
                myprint(f"req_id: {req_id}")
                myprint("=" * 40)
            
            app_intent_url = extract_app_intent_url(response.text)
            if app_intent_url:
                myprint("\n===== 提取的appIntentRedirectUrl =====")
                myprint(app_intent_url)
                myprint("=" * 40)
                # 返回响应对象、提取的URL和req_id
                return response, app_intent_url, req_id
        
        return response, None, req_id
        
    except Exception as e:
        myprint_all(f"process pay请求失败: {str(e)}")
        return None, None, None

def extract_app_intent_url(response_text):
    """从响应文本中提取appIntentRedirectUrl的value值并处理"""
    # 使用正则表达式提取appIntentRedirectUrl的value
    pattern = r'<input\s+type="hidden"\s+name="appIntentRedirectUrl"\s+value="([^"]+)"'
    match = re.search(pattern, response_text)
    
    if match:
        url_value = match.group(1)
        myprint(f"原始appIntentRedirectUrl值: {url_value}")
        
        # 处理URL：将&amp;替换为&，并对空格进行URL编码
        processed_url = url_value.replace('&amp;', '&').replace(' ', '%20')
        
        # 返回处理后的URL
        return processed_url
    
    myprint("未找到appIntentRedirectUrl元素")
    return None

# ====================== 主函数 ======================
def main_wrapper(amount, mail, mobile, brand=None, message=None, force_refresh=False, proxy_str=None, quantity=1, pay='phonepe'):
    """
    包装主函数，接收参数并执行完整的购买流程 - 支持代理
    返回app_intent_url和order_id
    """
    # 设置当前mobile到myprint函数
    myprint.current_mobile = mobile
    
    try:
        # 执行礼品卡购买流程，传入 brand 参数和 force_refresh 参数
        page_source, cookie_str, response_text = perform_gift_card_purchase(amount, mail, mobile, brand, message, force_refresh, quantity)
        
        if cookie_str is None or response_text is None:
            myprint_all("-- 礼品卡购买流程失败，退出")
            send_status_updates(mobile, "invalid", brand)
            clear_cache(mobile)
            return None, None, None, "礼品卡购买流程失败: 无法获取cookie或响应文本"
        
        # 记录礼品卡购买成功状态
        log_success(mobile, amount, mail, "perform_gift_card_purchase", "success")
        
        # 获取页面字段，传入pay参数
        extracted_fields = extract_page_fields(response_text, pay)
        print_extraction_results(extracted_fields)
        
        # 检查提取结果，如果失败则返回None, None并发送状态更新
        if not check_extraction_result(extracted_fields):
            myprint_all("-- cookie失效，页面字段提取失败，退出流程")
            send_status_updates(mobile, "invalid", brand)
            clear_cache(mobile)
            return None, None, None, "cookie失效，页面字段提取失败"
        
        # 发送第一个POST请求，传入pay参数
        myprint_all("\n发送第一个POST请求...")
        first_response = send_first_post_request(extracted_fields, cookie_str, mobile, amount, mail, pay, proxy_str)
        
        if first_response and first_response.status_code == 200:
            myprint_all("\n第一个POST请求成功")
            
            # 发送第二个POST请求两次，取第二次的响应文本
            myprint_all("\n发送第二个POST请求（第一次调用）...")
            second_response_first = send_second_post_request(extracted_fields, cookie_str, first_response, mobile, amount, mail, proxy_str)
            
            if second_response_first and second_response_first.status_code == 200:
                myprint_all("\n第二个POST请求（第一次调用）成功")
                
                # 等待一段时间再发送第二次
                time.sleep(random_delay(1000, 1500))
                myprint_all("\n发送第二个POST请求（第二次调用）...")
                second_response_second = send_second_post_request(extracted_fields, cookie_str, first_response, mobile, amount, mail, proxy_str)
                
                if second_response_second and second_response_second.status_code == 200:
                    myprint_all("\n第二个POST请求（第二次调用）成功")
                    
                    # 使用第二次调用的响应文本进行后续处理
                    myprint("\n使用第二次调用的响应文本进行后续处理...")
                    fields_from_second = extract_fields_from_response(second_response_second.text)
                    
                    # 打印提取结果
                    myprint("\n===== 第二个响应字段提取结果 =====")
                    for key, value in fields_from_second.items():
                        myprint(f"{key}: {value if value else '未找到'}")
                    myprint("=" * 40)
                    
                    # 发送下单请求
                    myprint_all("\n准备发送下单请求...")
                    order_response = send_place_order_request(extracted_fields, cookie_str, fields_from_second, mobile, amount, mail, proxy_str)
                    
                    if order_response and order_response.status_code == 200:
                        myprint_all("\n下单请求发送成功！")
                        
                        # 新增：发送process pay请求
                        if extracted_fields["purchase_id"]:
                            myprint_all("\n准备发送获取支付链接请求...")
                            process_pay_response, app_intent_url, req_id = send_process_pay_request(
                                extracted_fields["purchase_id"], 
                                cookie_str,
                                mobile,
                                amount,
                                mail,
                                proxy_str
                            )
                            
                            if process_pay_response and process_pay_response.status_code == 200:
                                myprint_all("\n获取支付链接请求发送成功！")
                                return app_intent_url, extracted_fields["purchase_id"], req_id, None
                            else:
                                myprint_all("\nprocess pay请求失败")
                                return None, None, None, "process pay请求失败"
                        else:
                            myprint_all("\n缺少purchase_id，无法发送process pay请求")
                            return None, None, None, "缺少purchase_id，无法发送process pay请求"
                    else:
                        myprint_all("\n下单请求失败")
                        return None, None, None, "下单请求失败"
                else:
                    myprint_all("\n第二个POST请求（第二次调用）失败")
                    return None, None, None, "第二个POST请求失败"
            else:
                myprint_all("\n第二个POST请求（第一次调用）失败")
                return None, None, None, "第二个POST请求失败"
        else:
            myprint_all("\n第一个POST请求失败")
            return None, None, None, "第一个POST请求失败"
    
    except Exception as e:
        error_msg = f"main_wrapper函数执行异常: {str(e)}"
        myprint_all(f"main_wrapper异常: {error_msg}")
        import traceback
        myprint_all(f"异常堆栈: {traceback.format_exc()}")
        return None, None, None, error_msg

# ====================== 新增：订单查询函数 ======================
def send_order_query_request(reqid, cookie_str, proxy_str=None):
    """
    发送订单查询请求 - 支持代理
    """
    url = "https://pay.amazon.in/aips/get-status"
    
    # 构建请求头部
    headers = {
        'x-requested-with': 'XMLHttpRequest',
        'user-agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1',
        'accept': '*/*',
        'content-type': 'application/x-www-form-urlencoded',
        'origin': 'https://pay.amazon.in',
        'sec-fetch-site': 'same-origin',
        'sec-fetch-mode': 'cors',
        'sec-fetch-dest': 'empty',
        'referer': 'https://pay.amazon.in/process-payment?clientId=AmazonRetail%3AChewbacca&purchaseId=404-3051577-3142703&callbackUrl=https%3A%2F%2Fwww.amazon.in%2Fgp%2Fbuy%2Fthankyou%2Fhandlers%2Fdisplay.html%3FapxRedirectionsComplete%3D1%26ref_%3Dchk_typ_mfa%26purchaseId%3D404-3051577-3142703',
        'accept-language': 'zh-CN,zh;q=0.9',
        'cookie': cookie_str,
        'priority': 'u=1, i'
    }
    
    # 构建POST数据
    data = f"aipsRequestId={reqid}&clientId=AmazonRetail%3AChewbacca"
    
    try:
        myprint(f"发送订单查询请求: reqid={reqid}")
        
        kwargs = {
            "headers": headers,
            "data": data,
            "timeout": 30,
            "verify": False
        }
        
        response = send_request_with_proxy(url, 'POST', proxy_str, **kwargs)
        
        myprint(f"订单查询响应状态码: {response.status_code}")
        myprint(f"订单查询响应内容: {response.text}")
        
        return response
    except Exception as e:
        myprint(f"订单查询请求失败: {str(e)}")
        return None

def parse_order_response(response_text):
    """
    解析订单查询响应
    返回: (is_success, response_data)
    """
    try:
        if not response_text:
            return False, None
            
        response_data = json.loads(response_text)
        
        # 检查status是否为SUCCESS
        if response_data.get('status') == 'SUCCESS':
            return True, response_data
        else:
            return False, response_data
            
    except json.JSONDecodeError as e:
        myprint(f"订单响应JSON解析失败: {str(e)}")
        return False, None
    except Exception as e:
        myprint(f"订单响应解析异常: {str(e)}")
        return False, None

def process_order_query(mobile, reqid, proxy_str=None):
    """
    处理订单查询的主要逻辑 - 支持代理
    返回: (success, result_data, error_message)
    """
    # 设置当前mobile到myprint函数
    myprint.current_mobile = mobile
    
    myprint(f"开始处理订单查询: mobile={mobile}, reqid={reqid}")
    
    # 1. 获取cookie
    cookie_str = get_cached_cookie(mobile)
    
    # 如果没有缓存或已过期，通过浏览器获取
    if not cookie_str:
        myprint("缓存中没有找到cookie，通过浏览器获取")
        cookie_str = get_cookie_from_browser(mobile)
        if not cookie_str:
            error_msg = 'Failed to get cookie'
            myprint(f"获取cookie失败: {error_msg}")
            return False, None, error_msg
    
    # 2. 发送订单查询请求
    response = send_order_query_request(reqid, cookie_str, proxy_str)
    if not response or response.status_code != 200:
        error_msg = f'Order query request failed with status: {getattr(response, "status_code", "No response")}'
        myprint(f"订单查询请求失败: {error_msg}")
        return False, None, error_msg
    
    # 3. 解析响应
    is_success, response_data = parse_order_response(response.text)
    
    if is_success:
        myprint(f"订单查询成功: reqid={reqid}, status=SUCCESS")
        return True, response_data, None
    else:
        myprint(f"订单查询失败: reqid={reqid}, status={response_data.get('status') if response_data else 'Unknown'}")
        return False, response_data, f"Order status is not SUCCESS: {response_data.get('status') if response_data else 'Unknown'}"

# ====================== 新增：分析订单 ======================
def analyze_orders(html_content):
    """
    分析订单HTML内容，提取订单ID和状态
    """
    orders = []
    
    # 使用BeautifulSoup解析HTML
    soup = BeautifulSoup(html_content, 'html.parser')
    
    # 查找所有订单列表项
    order_elements = soup.find_all('li', class_='a-spacing-none')
    
    for order_element in order_elements:
        order_html = str(order_element)
        
        # 提取订单ID
        order_id = None
        link_element = order_element.find('a', class_='item-card__link')
        if link_element and 'href' in link_element.attrs:
            href = link_element['href']
            order_id_match = re.search(r'orderID=([^&]+)', href)
            if order_id_match:
                order_id = order_id_match.group(1)
        
        # 确定订单状态
        if 'a-alert-content' in order_html:
            order_status = 'fail'
        elif 'a-truncate-ful' in order_html:
            order_status = 'succ'
        else:
            order_status = 'fail'
        
        # 如果成功提取到订单ID，添加到结果列表
        if order_id:
            orders.append({
                'order_id': order_id,
                'order_status': order_status
            })
    
    return orders

# ====================== Flask接口 ======================
@app.route('/purchase', methods=['POST'])
def purchase_gift_card():
    try:
        # 获取请求参数
        amount = request.form.get('amount')
        mail = request.form.get('mail')
        mobile = request.form.get('mobile')
        brand = request.form.get('brand')
        message = request.form.get('message')
        force_refresh = request.form.get('force_refresh', '0')
        proxy_str = request.form.get('proxy')  # 新增代理参数
        quantity = request.form.get('quantity', '1')  # 新增quantity参数，默认值为1
        pay = request.form.get('pay', 'phonepe')  # 新增pay参数，默认值为phonepe
        
        # 验证pay参数的有效性
        if pay not in ['phonepe', 'paytm']:
            pay = 'phonepe'  # 如果pay参数不是phonepe或paytm，使用默认值phonepe
        
        if not all([amount, mail, mobile]):
            return jsonify({'error': 'Missing required parameters: amount, mail, mobile'}), 400
        
        # 检查用户数据目录是否被占用
        user_data_dir = f"c:/ucache/{mobile}"
        if is_chrome_with_user_data_running(user_data_dir):
            myprint_all("\n用户目录已有chrome进程窗口运行，关闭chrome后重试")
            return jsonify({
                'error': f'Chrome instance with user data directory {user_data_dir} is already running. Please wait for it to complete or clear the existing process.'
            }), 409  # 409 Conflict
        
        # 转换金额为整数
        try:
            amount = int(amount)
        except ValueError:
            return jsonify({'error': 'Amount must be a number'}), 400
        
        # 转换quantity为整数
        try:
            quantity = int(quantity)
        except ValueError:
            return jsonify({'error': 'Quantity must be a number'}), 400
        
        # 转换force_refresh为布尔值
        force_refresh = force_refresh == '1'
        
        # 执行购买流程，传入代理参数、quantity参数和pay参数
        app_intent_url, order_id, req_id, exception_info = main_wrapper(amount, mail, mobile, brand, message, force_refresh, proxy_str, quantity, pay)
        
        if app_intent_url and order_id:
            # 发送valid状态更新
            send_status_update(mobile, "valid")
            return jsonify({
                'app_intent_url': app_intent_url,
                'order_id': order_id,
                'req_id': req_id,
                'pay': pay  # 返回使用的pay方式
            })
        else:
            error_msg = 'Failed to process purchase'
            if exception_info:
                error_msg += f': {exception_info}'
            return jsonify({'error': error_msg, 'exception_info': exception_info}), 500
            
    except Exception as e:
        return jsonify({'error': 'Internal server error', 'exception_info': str(e)}), 500

@app.route('/amazon/query-order', methods=['GET'])
def query_order_status():
    """
    查询订单状态的web接口 - 支持代理
    接收GET请求，获取mobile和reqid参数
    """
    # 设置查询开始时间
    start_time = datetime.now()
    
    try:
        # 获取请求参数
        mobile = request.args.get('mobile')
        reqid = request.args.get('reqid')
        proxy_str = request.args.get('proxy')  # 新增代理参数
        
        # 记录查询开始
        query_log.current_mobile = mobile
        query_log(f"=== 开始查询订单状态 ===")
        query_log(f"请求参数: mobile={mobile}, reqid={reqid}, proxy={'已设置' if proxy_str else '未设置'}")
        
        # 参数验证
        if not mobile or not reqid:
            error_msg = "Missing required parameters: mobile and reqid"
            query_log(f"参数验证失败: {error_msg}")
            return jsonify({
                'status': 'fail', 
                'error': error_msg,
                'order_status': 'unknown',
                'mobile': mobile,
                'reqid': reqid
            }), 400
        
        # 处理订单查询
        success, result_data, error_msg = process_order_query(mobile, reqid, proxy_str)
        
        # 计算查询耗时
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        query_log(f"订单状态查询完成，总耗时: {duration:.2f} 秒")
        
        if success:
            query_log(f"订单状态: SUCCESS, reqid={reqid}")
            return jsonify({
                'status': 'success',
                'order_status': 'SUCCESS',
                'mobile': mobile,
                'reqid': reqid
            })
        else:
            query_log(f"订单状态: FAILED, reqid={reqid}, error={error_msg}")
            return jsonify({
                'status': 'success',  # 接口调用成功，但订单状态不是SUCCESS
                'order_status': 'FAILED',
                'error': error_msg,
                'mobile': mobile,
                'reqid': reqid
            })
            
    except Exception as e:
        error_msg = f'Internal server error: {str(e)}'
        query_log(f"订单状态查询异常: {error_msg}")
        query_log(f"异常类型: {type(e).__name__}")
        import traceback
        query_log(f"异常堆栈: {traceback.format_exc()}")
        
        return jsonify({
            'status': 'fail',
            'error': error_msg,
            'order_status': 'unknown',
            'mobile': mobile,
            'reqid': reqid
        }), 500

@app.route('/query', methods=['GET'])
def query_orders():
    # 设置查询开始时间
    start_time = datetime.now()
    
    try:
        # 获取请求参数
        mobile = request.args.get('mobile')
        nocache = request.args.get('nocache', '0')
        proxy_str = request.args.get('proxy')  # 新增代理参数
        
        # 记录查询开始
        query_log.current_mobile = mobile
        query_log(f"=== 开始查询订单 ===")
        query_log(f"请求参数: mobile={mobile}, nocache={nocache}, proxy={'已设置' if proxy_str else '未设置'}")
        
        if not mobile:
            error_msg = "Missing required parameter: mobile"
            query_log(f"参数验证失败: {error_msg}")
            log_query_result(mobile, nocache, "fail", error_msg=error_msg)
            return jsonify({'status': 'fail', 'error': error_msg}), 400
        
        # 设置当前mobile到myprint函数（保持原有功能）
        myprint.current_mobile = mobile
        
        # 获取缓存的cookie
        cookie_str = None
        cache_source = "unknown"
        
        # 检查是否需要使用缓存
        if nocache == '1':
            # nocache=1，不使用缓存，直接通过浏览器获取
            query_log("nocache=1，跳过缓存，直接通过浏览器获取cookie")
            cookie_str = get_cookie_from_browser(mobile)
            cache_source = "browser_fresh"
        else:
            # nocache不为1或没有nocache参数，走原有流程
            query_log("使用缓存流程获取cookie")
            # 注意：查询接口只使用mobile作为key，因为查询不涉及brand
            cookie_str = get_cached_cookie(mobile, None)
            cache_source = "cache"
            
            # 如果没有缓存或已过期，通过浏览器获取
            if not cookie_str:
                query_log("缓存不存在或已过期，通过浏览器获取cookie")
                cookie_str = get_cookie_from_browser(mobile)
                cache_source = "browser_fallback"
        
        query_log(f"cookie获取结果: 来源={cache_source}, 是否成功={cookie_str is not None}")
        
        if not cookie_str:
            error_msg = "Failed to get cookie"
            query_log(f"cookie获取失败: {error_msg}")
            log_query_result(mobile, nocache, "fail", error_msg=error_msg)
            return jsonify({'status': 'fail', 'error': error_msg}), 500
        
        # 构建请求头
        headers = {
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'accept-language': 'zh-CN,zh;q=0.9',
            'cookie': cookie_str,
            'device-memory': '8',
            'downlink': '1.5',
            'dpr': '1',
            'ect': '3g',
            'priority': 'u=0, i',
            'referer': 'https://www.amazon.in/gp/css/order-history?ref_=navm_accountmenu_orders',
            'rtt': '400',
            'sec-ch-device-memory': '8',
            'sec-ch-dpr': '1',
            'sec-ch-viewport-width': '414',
            'sec-fetch-dest': 'document',
            'sec-fetch-mode': 'navigate',
            'sec-fetch-site': 'same-origin',
            'sec-fetch-user': '?1',
            'upgrade-insecure-requests': '1',
            'user-agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1',
            'viewport-width': '414'
        }
        
        # 发送请求
        url = 'https://www.amazon.in/your-orders/orders?orderFilter=all&timeFilter=last30&ref_=ppx_yo2ov_mob_b_filter_d30_all'
        query_log(f"发送查询请求到: {url}")
        
        # 使用支持代理的请求函数
        kwargs = {
            "headers": headers,
            "timeout": 30,
            "verify": False
        }
        
        response = send_request_with_proxy(url, 'GET', proxy_str, **kwargs)
        
        query_log(f"请求响应状态码: {response.status_code}")
        query_log(f"响应内容长度: {len(response.text)} 字节")
        
        if response.status_code == 200:
            # 检查是否包含"Sign in"
            if "Sign in" in response.text:
                error_msg = "Cookie expired or invalid, redirect to sign in page"
                query_log(f"Cookie失效: {error_msg}")
                log_query_result(mobile, nocache, "fail", error_msg=error_msg)
                return jsonify({'status': 'fail', 'error': error_msg}), 200

            # 分析订单
            query_log("开始分析订单数据...")
            orders = analyze_orders(response.text)
            query_log(f"订单分析完成: 共找到 {len(orders)} 个订单")
            
            # 记录每个订单的详细信息
            for i, order in enumerate(orders):
                query_log(f"订单 {i+1}: ID={order['order_id']}, 状态={order['order_status']}")
            
            # 计算查询耗时
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            query_log(f"查询完成，总耗时: {duration:.2f} 秒")
            
            # 记录成功结果
            log_query_result(mobile, nocache, "success", len(orders))
            
            return jsonify({'status': 'success', 'orders': orders})
        else:
            error_msg = f'Request failed with status code: {response.status_code}'
            query_log(f"请求失败: {error_msg}")
            log_query_result(mobile, nocache, "fail", error_msg=error_msg)
            return jsonify({'status': 'fail', 'error': error_msg}), 500
            
    except requests.exceptions.Timeout as e:
        error_msg = f"Request timeout: {str(e)}"
        query_log(f"请求超时异常: {error_msg}")
        log_query_result(mobile, nocache, "fail", error_msg=error_msg)
        return jsonify({'status': 'fail', 'error': error_msg}), 500
        
    except requests.exceptions.ConnectionError as e:
        error_msg = f"Connection error: {str(e)}"
        query_log(f"连接异常: {error_msg}")
        log_query_result(mobile, nocache, error_msg=error_msg)
        return jsonify({'status': 'fail', 'error': error_msg}), 500
        
    except Exception as e:
        error_msg = f'Internal server error: {str(e)}'
        query_log(f"未预期异常: {error_msg}")
        query_log(f"异常类型: {type(e).__name__}")
        import traceback
        query_log(f"异常堆栈: {traceback.format_exc()}")
        log_query_result(mobile, nocache, "fail", error_msg=error_msg)
        return jsonify({'status': 'fail', 'error': error_msg}), 500

# ====================== 新增缓存管理接口 ======================
@app.route('/cache/info', methods=['GET'])
def get_cache_info_api():
    """获取缓存信息接口"""
    cache_info = get_cache_info()
    return jsonify(cache_info)

@app.route('/cache/clear', methods=['POST'])
def clear_cache_api():
    """清除缓存接口"""
    try:
        mobile = request.form.get('mobile')
        brand = request.form.get('brand')
        
        clear_cache(mobile, brand)
        
        if mobile and brand:
            message = f"已清除缓存: mobile={mobile}, brand={brand}"
        elif mobile:
            message = f"已清除mobile={mobile}的所有缓存"
        else:
            message = "已清除所有缓存"
            
        return jsonify({'status': 'success', 'message': message})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ====================== 新增：更新cookie接口 ======================
@app.route('/amazon/update-cookie', methods=['POST'])
def update_cookie_api():
    """
    更新cookie和页面变量的web接口
    """
    try:
        # 获取POST参数
        mobile = request.form.get('mobile')
        brand = request.form.get('brand')
        cookie_str = request.form.get('cookie_str')
        page_source = request.form.get('page_source')
        
        # 记录请求开始
        myprint.current_mobile = mobile
        myprint(f"=== 开始更新cookie和页面变量 ===")
        myprint(f"请求参数: mobile={mobile}, brand={brand}")
        myprint(f"cookie_str长度: {len(cookie_str) if cookie_str else 0}")
        myprint(f"page_source长度: {len(page_source) if page_source else 0}")
        
        # 参数验证
        if not all([mobile, cookie_str, page_source]):
            error_msg = "Missing required parameters: mobile, cookie_str, page_source"
            myprint(f"参数验证失败: {error_msg}")
            return jsonify({
                'status': 'fail', 
                'error': error_msg
            }), 400
        
        # 1. 对page_source进行处理，获取page_vars
        myprint("开始提取页面变量...")
        page_vars = extract_init_page_variables(page_source)
        
        myprint("页面变量提取结果:")
        myprint(f"session_id: {page_vars['session_id']}")
        myprint(f"offer_listing_id: {page_vars['offer_listing_id']}")
        myprint(f"design_asin: {page_vars['design_asin']}")
        myprint(f"sender_name: {page_vars['sender_name']}")
        
        # 检查必要的页面变量是否提取成功
        required_vars = ['session_id', 'offer_listing_id', 'design_asin']
        missing_vars = [var for var in required_vars if not page_vars.get(var)]
        
        if missing_vars:
            error_msg = f"Failed to extract required page variables: {missing_vars}"
            myprint(f"页面变量提取失败: {error_msg}")
            return jsonify({
                'status': 'fail',
                'error': error_msg,
                'missing_vars': missing_vars
            }), 400
        
        # 2. 调用update_cache更新本地cache
        myprint("开始更新缓存...")
        try:
            update_cache(mobile, brand, cookie_str, page_vars)
            myprint("缓存更新成功")
        except Exception as cache_error:
            error_msg = f"Failed to update cache: {str(cache_error)}"
            myprint(f"缓存更新失败: {error_msg}")
            return jsonify({
                'status': 'fail',
                'error': error_msg
            }), 500
        
        # 3. 返回操作成功信息
        success_msg = "Cookie and page variables updated successfully"
        myprint(f"接口调用成功: {success_msg}")
        
        return jsonify({
            'status': 'success',
            'message': success_msg,
            'data': {
                'mobile': mobile,
                'brand': brand,
                'page_vars_extracted': {
                    'session_id': bool(page_vars['session_id']),
                    'offer_listing_id': bool(page_vars['offer_listing_id']),
                    'design_asin': bool(page_vars['design_asin']),
                    'sender_name': bool(page_vars['sender_name'])
                }
            }
        })
        
    except Exception as e:
        error_msg = f'Internal server error: {str(e)}'
        myprint(f"更新cookie接口异常: {error_msg}")
        myprint(f"异常类型: {type(e).__name__}")
        import traceback
        myprint(f"异常堆栈: {traceback.format_exc()}")
        
        return jsonify({
            'status': 'fail',
            'error': error_msg
        }), 500

# 缓存下单准备接口
@app.route('/place', methods=['POST'])
def place_gift_card():
    try:
        # 获取请求参数
        amount = request.form.get('amount')
        mail = request.form.get('mail')
        mobile = request.form.get('mobile')
        brand = request.form.get('brand')
        message = request.form.get('message')
        force_refresh = request.form.get('force_refresh', '0')
        proxy_str = request.form.get('proxy')
        quantity = request.form.get('quantity', '1')
        pay = request.form.get('pay', 'phonepe')
        
        # 验证pay参数的有效性
        if pay not in ['phonepe', 'paytm']:
            pay = 'phonepe'
        
        if not all([amount, mail, mobile]):
            return jsonify({'error': 'Missing required parameters: amount, mail, mobile'}), 400
        
        # 检查用户数据目录是否被占用
        user_data_dir = f"c:/ucache/{mobile}"
        if is_chrome_with_user_data_running(user_data_dir):
            myprint_all("\n用户目录已有chrome进程窗口运行，关闭chrome后重试")
            return jsonify({
                'error': f'Chrome instance with user data directory {user_data_dir} is already running. Please wait for it to complete or clear the existing process.'
            }), 409
        
        # 转换金额为整数
        try:
            amount = int(amount)
        except ValueError:
            return jsonify({'error': 'Amount must be a number'}), 400
        
        # 转换quantity为整数
        try:
            quantity = int(quantity)
        except ValueError:
            return jsonify({'error': 'Quantity must be a number'}), 400
        
        # 转换force_refresh为布尔值
        force_refresh = force_refresh == '1'
        
        # 设置当前mobile到myprint函数
        myprint.current_mobile = mobile
        
        # 执行礼品卡购买流程，传入 brand 参数和 force_refresh 参数
        page_source, cookie_str, response_text = perform_gift_card_purchase(amount, mail, mobile, brand, message, force_refresh, quantity)
        
        if cookie_str is None or response_text is None:
            myprint_all("-- 礼品卡购买流程失败，退出")
            send_status_updates(mobile, "invalid", brand)
            clear_cache(mobile)
            return jsonify({'error': '礼品卡购买流程失败', 'exception_info': 'Failed to perform gift card purchase process'}), 500
        
        # 记录礼品卡购买成功状态
        log_success(mobile, amount, mail, "perform_gift_card_purchase", "success")
        
        # 获取页面字段，传入pay参数
        extracted_fields = extract_page_fields(response_text, pay)
        print_extraction_results(extracted_fields)
        
        # 检查提取结果，如果失败则返回错误
        if not check_extraction_result(extracted_fields):
            myprint_all("-- cookie失效，页面字段提取失败，退出流程")
            send_status_updates(mobile, "invalid", brand)
            clear_cache(mobile)
            return jsonify({'error': 'Cookie失效，页面字段提取失败', 'exception_info': 'Cookie expired or required page fields extraction failed'}), 500

        # 发送第一个POST请求，传入pay参数
        myprint_all("\n发送第一个POST请求...")
        first_response = send_first_post_request(extracted_fields, cookie_str, mobile, amount, mail, pay, proxy_str)
        
        if first_response and first_response.status_code == 200:
            myprint_all("\n第一个POST请求成功")
            
            # 发送第二个POST请求两次，取第二次的响应文本
            myprint_all("\n发送第二个POST请求（第一次调用）...")
            second_response_first = send_second_post_request(extracted_fields, cookie_str, first_response, mobile, amount, mail, proxy_str)
            
            if second_response_first and second_response_first.status_code == 200:
                myprint_all("\n第二个POST请求（第一次调用）成功")
                
                # 等待一段时间再发送第二次
                time.sleep(random_delay(1000, 1500))
                myprint_all("\n发送第二个POST请求（第二次调用）...")
                second_response_second = send_second_post_request(extracted_fields, cookie_str, first_response, mobile, amount, mail, proxy_str)
                
                if second_response_second and second_response_second.status_code == 200:
                    myprint_all("\n第二个POST请求（第二次调用）成功")
                    
                    # 使用第二次调用的响应文本进行后续处理
                    myprint("\n使用第二次调用的响应文本进行后续处理...")
                    fields_from_second = extract_fields_from_response(second_response_second.text)
                    
                    # 打印提取结果
                    myprint("\n===== 第二个响应字段提取结果 =====")
                    for key, value in fields_from_second.items():
                        myprint(f"{key}: {value if value else '未找到'}")
                    myprint("=" * 40)
                    
                    # 发送下单请求
                    myprint_all("\n准备发送下单请求...")
                    order_response = send_place_order_request(extracted_fields, cookie_str, fields_from_second, mobile, amount, mail, proxy_str)
                    
                    if order_response and order_response.status_code == 200:
                        myprint_all("\n下单请求发送成功！")
                        
                        # 发送valid状态更新
                        send_status_update(mobile, "valid")
                        
                        # 直接返回所需字段，不发送process pay请求
                        return jsonify({
                            'purchase_id': extracted_fields["purchase_id"],
                            'mobile': mobile,
                            'amount': amount,
                            'brand': brand if brand else 'default',
                            'mail': mail,
                            'message': message if message else '',
                            'pay': pay,
                            'proxy': proxy_str if proxy_str else ''
                        })
                    else:
                        myprint_all("\n下单请求失败")
                        return jsonify({'error': '下单请求失败', 'exception_info': 'Place order request failed'}), 500
                else:
                    myprint_all("\n第二个POST请求（第二次调用）失败")
                    return jsonify({'error': '第二个POST请求失败', 'exception_info': 'Second POST request failed'}), 500
            else:
                myprint_all("\n第二个POST请求（第一次调用）失败")
                return jsonify({'error': '第二个POST请求失败', 'exception_info': 'Second POST request failed'}), 500
        else:
            myprint_all("\n第一个POST请求失败")
            return jsonify({'error': '第一个POST请求失败', 'exception_info': 'First POST request failed'}), 500
            
    except Exception as e:
        return jsonify({'error': 'Internal server error', 'exception_info': str(e)}), 500

# 缓存下单获取链接接口
@app.route('/paylink', methods=['POST'])
def get_payment_link():
    try:
        # 获取请求参数
        mobile = request.form.get('mobile')
        purchase_id = request.form.get('purchase_id')
        proxy_str = request.form.get('proxy')
        
        if not all([mobile, purchase_id]):
            return jsonify({'error': 'Missing required parameters: mobile, purchase_id'}), 400
        
        # 获取缓存的cookie
        cookie_str = get_cached_cookie(mobile)
        if not cookie_str:
            return jsonify({
                'status': 'fail',
                'error': 'Cookie not found or expired for the given mobile'
            }), 400
        
        # 调用send_process_pay_request函数，amount和email设置为空
        process_pay_response, app_intent_url, req_id = send_process_pay_request(
            purchase_id, 
            cookie_str,
            mobile,
            "",  # amount设置为空
            "",  # email设置为空
            proxy_str
        )
        
        if process_pay_response and process_pay_response.status_code == 200 and app_intent_url:
            return jsonify({
                'app_intent_url': app_intent_url,
                'purchase_id': purchase_id,
                'req_id': req_id
            })
        else:
            return jsonify({'error': 'Failed to get payment link'}), 500
            
    except Exception as e:
        return jsonify({'error': f'Internal server error: {str(e)}'}), 500

# 在Flask应用启动前添加缓存加载
if __name__ == '__main__':
    # 启动时从文件加载缓存
    myprint("正在从文件加载缓存数据...")
    load_cache_from_file()
    myprint(f"当前内存缓存数量: {len(cache_storage)}")
    
    # 启动Flask应用
    app.run(host='0.0.0.0', port=5000, debug=True)