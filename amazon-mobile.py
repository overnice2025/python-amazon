import json
import requests
from flask import Flask, request, jsonify
import os

app = Flask(__name__)

# 全局变量
mobile_status_map = {}
config = {}

def load_config():
    """加载配置文件"""
    global config
    try:
        with open('config.txt', 'r', encoding='utf-8') as f:
            for line in f:
                if '=' in line:
                    key, value = line.strip().split('=', 1)
                    config[key.strip()] = value.strip()
    except FileNotFoundError:
        print("配置文件 config.txt 不存在，使用默认配置")
        config = {
            'base_url': 'http://localhost:5000',
            'warnUrl': 'http://localhost:5000/warn'
        }

def save_mobile_status():
    """保存mobile状态到文件"""
    with open('mobile_status.json', 'w', encoding='utf-8') as f:
        json.dump(mobile_status_map, f, ensure_ascii=False, indent=2)

def load_mobile_status():
    """从文件加载mobile状态"""
    global mobile_status_map
    try:
        with open('mobile_status.json', 'r', encoding='utf-8') as f:
            mobile_status_map = json.load(f)
    except FileNotFoundError:
        print("mobile状态文件不存在，初始化空表")
        mobile_status_map = {}

def query_amazon_api(mobile, nocache=None):
    """查询亚马逊API"""
    base_url = config.get('base_url', 'http://localhost:5000')
    
    # 构建查询URL
    if nocache is not None:
        query_url = f"{base_url}/query?mobile={mobile}&nocache={nocache}"
    else:
        query_url = f"{base_url}/query?mobile={mobile}"
    
    try:
        response = requests.get(query_url, timeout=60)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        return {"status": "error", "error": str(e)}

def send_warning(mobile, status):
    """发送警告信息"""
    warn_url = config.get('warnUrl')
    if not warn_url:
        print("警告URL未配置")
        return
    
    try:
        params = {'mobile': mobile, 'status': status}
        response = requests.get(warn_url, params=params, timeout=10)
        print(f"发送告警，手机号：{mobile}")
        return response.status_code == 200
    except requests.exceptions.RequestException as e:
        print(f"发送警告失败: {e}")
        return False

def update_mobile_status(mobile, query_result):
    """更新mobile状态并处理警告"""
    status = "valid"
    
    if (query_result.get('status') == 'fail' and 
        'Cookie expired' in query_result.get('error', '')):
        status = "invalid"
        # 发送警告
        send_warning(mobile, status)
    
    # 更新状态表
    mobile_status_map[mobile] = status
    # 保存到文件
    save_mobile_status()
    
    return status

@app.route('/amazon/update-status', methods=['GET', 'POST'])
def update_status():
    """更新mobile状态接口"""
    # 获取参数
    if request.method == 'GET':
        mobile = request.args.get('mobile')
        status = request.args.get('status')
        token = request.args.get('token')
    else:
        mobile = request.form.get('mobile')
        status = request.form.get('status')
        token = request.form.get('token')
    
    # 验证必填参数
    if not mobile or not status or not token:
        return jsonify({
            'status': 'error', 
            'error': '参数缺失，需要mobile、status、token参数'
        }), 400
    
    # a) 验证token是否与配置文件中的auth_token值一致
    auth_token = config.get('auth_token')
    if not auth_token or token != auth_token:
        return jsonify({
            'status': 'error',
            'error': 'token验证失败'
        }), 401
    
    # b) status值为valid或invalid，如果都不是，则status值设为invalid
    if status not in ['valid', 'invalid']:
        status = 'invalid'
    
    # c) 基于mobile、status更新内存中的mobile_status_map，并保存到文件
    mobile_status_map[mobile] = status
    save_mobile_status()
    
    return jsonify({
        'status': 'success',
        'message': f'手机号 {mobile} 状态已更新为 {status}'
    })

@app.route('/amazon/query', methods=['GET'])
def amazon_query():
    """查询亚马逊接口"""
    mobile = request.args.get('mobile')
    nocache = request.args.get('nocache')  # 获取nocache参数
    
    if not mobile:
        return jsonify({'status': 'error', 'error': 'mobile参数缺失'}), 400
    
    # 查询亚马逊API，传递nocache参数
    query_result = query_amazon_api(mobile, nocache)
    
    # 更新mobile状态
    update_mobile_status(mobile, query_result)
    
    # 返回原始查询结果
    return jsonify(query_result)

@app.route('/amazon/mobile-status', methods=['GET'])
def mobile_status():
    """获取所有mobile状态"""
    # 修改返回格式，将键值对转换为对象数组
    status_list = []
    for mobile, status in mobile_status_map.items():
        status_list.append({
            "mobile": mobile,
            "status": status
        })
    
    return jsonify(status_list)

@app.route('/amazon/check', methods=['GET'])
def check_mobiles():
    """检查mobile状态
    参数:
    - status: 如果为'invalid'，则只检查invalid状态的mobile；否则检查所有mobile
    """
    status_filter = request.args.get('status')
    
    # 根据status参数确定要检查的mobile列表
    if status_filter == 'invalid':
        # 只处理invalid状态的mobile
        mobiles_to_check = [mobile for mobile, status in mobile_status_map.items() 
                          if status == 'invalid']
    else:
        # 处理所有mobile
        mobiles_to_check = list(mobile_status_map.keys())
    
    results = []
    
    for mobile in mobiles_to_check:
        # 重新查询，强制不使用缓存（nocache=1）
        query_result = query_amazon_api(mobile, nocache=1)
        # 更新状态
        new_status = update_mobile_status(mobile, query_result)
        results.append({
            "mobile": mobile,
            "status": new_status
        })
    
    return jsonify(results)

def initialize_app():
    """初始化应用"""
    load_config()
    load_mobile_status()
    print("应用初始化完成")
    print(f"当前配置: {config}")
    print(f"当前mobile状态记录数: {len(mobile_status_map)}")

if __name__ == '__main__':
    # 初始化应用
    initialize_app()
    
    # 启动Flask应用
    app.run(host='0.0.0.0', port=5050, debug=True)