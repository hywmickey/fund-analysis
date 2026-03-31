#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
基金净值数据抓取与回撤分析工具

功能：
1. 从天天基金网抓取基金净值数据
2. 增量更新：只抓取新增数据，追加到现有文件
3. 计算历史回撤记录并按排名显示

使用方法：
    python3 fund_analyzer.py <基金代码> [显示百分比]
    python3 fund_analyzer.py --full <基金代码>    # 强制重新抓取全部数据

示例：
    python3 fund_analyzer.py 270042              # 分析广发纳斯达克100
    python3 fund_analyzer.py 270042 5            # 显示前5%的回撤记录
    python3 fund_analyzer.py --full 270042       # 强制重新抓取全部数据
"""

import urllib.request
import urllib.parse
import csv
import re
import sys
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

# 默认缓存目录：workspace/cache/fund-data
DEFAULT_CACHE_DIR = Path(__file__).parent.parent.parent.parent / "cache" / "fund-data"


# ============================================================
# 数据抓取模块
# ============================================================

def get_fund_info(fund_code):
    """获取基金基本信息"""
    # 尝试从基金详情页获取名称
    url = f"http://fundgz.1234567.com.cn/js/{fund_code}.js"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as response:
            content = response.read().decode('utf-8')
        
        # 格式: fundxxxyyy({"fundcode":"270042","name":"广发纳斯达克100指数A",...})
        name_match = re.search(r'"name":"([^"]+)"', content)
        if name_match:
            return name_match.group(1).strip()
    except:
        pass
    
    # 备用方案：从天天基金详情页获取
    try:
        url = f"http://fund.eastmoney.com/{fund_code}.html"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as response:
            content = response.read().decode('utf-8')
        
        name_match = re.search(r'<span class="funCur-FundName">(.*?)</span>', content)
        if name_match:
            return name_match.group(1).strip()
    except:
        pass
    
    return f"基金{fund_code}"


def parse_table_data(table_data, fund_code, fund_name):
    """解析表格数据"""
    rows = []
    for line in table_data.split('<tr>'):
        if '<td' in line:
            cells = []
            for cell_match in re.finditer(r'<td[^>]*>(.*?)</td>', line, re.DOTALL):
                cell_content = cell_match.group(1)
                text = re.sub(r'<[^>]+>', '', cell_content).strip()
                cells.append(text)

            if len(cells) >= 3:
                date_str = cells[0]
                nav = cells[1]
                acc_nav = cells[2] if len(cells) > 2 else ""
                daily_change = cells[3] if len(cells) > 3 else ""

                if re.match(r'\d{4}-\d{2}-\d{2}', date_str):
                    rows.append({
                        "净值日期": date_str,
                        "单位净值": nav,
                        "累计净值": acc_nav,
                        "日涨跌幅": daily_change
                    })
    return rows


def fetch_fund_data(fund_code, since_date=None):
    """
    从天天基金获取基金净值数据
    
    Args:
        fund_code: 基金代码
        since_date: 只获取此日期之后的数据 (格式: YYYY-MM-DD)
    
    Returns:
        (fund_name, rows) 基金名称和数据列表
    """
    url = "http://fund.eastmoney.com/f10/F10DataApi.aspx"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    all_rows = []
    page = 1
    per_page = 100
    fund_name = ""
    
    if since_date:
        print(f"获取 {since_date} 之后的新数据...")
    else:
        print("获取全部历史数据...")

    while True:
        params = {
            "type": "lsjz",
            "code": fund_code,
            "page": page,
            "per": per_page,
            "rt": int(datetime.now().timestamp() * 1000)
        }

        full_url = url + "?" + urllib.parse.urlencode(params)

        try:
            req = urllib.request.Request(full_url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as response:
                content = response.read().decode('utf-8')

            if page == 1:
                name_match = re.search(r'fundnameinfo[^>]*>([^<]+)<', content)
                if name_match:
                    fund_name = name_match.group(1).strip()
                else:
                    name_match = re.search(r'var\s+fundName\s*=\s*["\']([^"\']+)["\']', content)
                    fund_name = name_match.group(1) if name_match else get_fund_info(fund_code)

            pages_match = re.search(r'pages:\s*(\d+)', content)
            total_pages = int(pages_match.group(1)) if pages_match else 1

            data_match = re.search(r'content:"(.*?)"', content)
            if not data_match:
                break

            table_data = data_match.group(1).replace("\\/", "/")
            rows = parse_table_data(table_data, fund_code, fund_name)
            
            # 如果指定了日期，过滤掉旧数据
            if since_date and rows:
                rows = [r for r in rows if r['净值日期'] > since_date]
                if not rows:
                    print(f"数据已是最新，无需更新")
                    break
            
            all_rows.extend(rows)
            
            print(f"已获取第 {page}/{total_pages} 页，累计 {len(all_rows)} 条新记录")

            # 如果是最后一页，或者获取到的数据已经早于since_date，停止
            if page >= total_pages:
                break
            if since_date and rows and rows[-1]['净值日期'] <= since_date:
                break

            page += 1
            time.sleep(0.2)

        except Exception as e:
            print(f"获取第 {page} 页数据失败: {e}")
            break

    # 将数据按日期正序排列（最早在前）
    all_rows.reverse()
    
    return fund_name, all_rows


def load_existing_data(csv_file):
    """
    读取现有CSV数据
    
    Returns:
        (rows, latest_date) 数据列表和最新日期
    """
    if not os.path.exists(csv_file):
        return [], None
    
    rows = []
    latest_date = None
    
    with open(csv_file, 'r', encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        next(reader)  # 跳过标题
        for row in reader:
            if len(row) >= 3:
                rows.append({
                    "净值日期": row[0],
                    "单位净值": row[1],
                    "累计净值": row[2],
                    "日涨跌幅": row[3] if len(row) > 3 else ""
                })
                if latest_date is None or row[0] > latest_date:
                    latest_date = row[0]
    
    return rows, latest_date


def save_to_csv(data, filename, mode='w'):
    """保存数据到CSV文件"""
    if not data:
        return 0
    
    with open(filename, mode, newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=["净值日期", "单位净值", "累计净值", "日涨跌幅"])
        if mode == 'w':
            writer.writeheader()
        for row in data:
            writer.writerow({
                "净值日期": row["净值日期"],
                "单位净值": row["单位净值"],
                "累计净值": row["累计净值"],
                "日涨跌幅": row["日涨跌幅"]
            })
    
    return len(data)


def update_fund_data(fund_code, force_full=False, cache_dir=None):
    """
    更新基金数据（增量更新或全量抓取）
    
    Args:
        fund_code: 基金代码
        force_full: 是否强制全量抓取
        cache_dir: 缓存目录路径，默认使用 DEFAULT_CACHE_DIR
    
    Returns:
        (csv_file, fund_name, total_count)
    """
    # 确定缓存目录
    if cache_dir is None:
        cache_dir = DEFAULT_CACHE_DIR
    else:
        cache_dir = Path(cache_dir)
    
    # 确保目录存在
    cache_dir.mkdir(parents=True, exist_ok=True)
    
    # 先获取基金名称
    fund_name = get_fund_info(fund_code)
    
    # 文件名格式：基金代码_基金名称.csv
    csv_file = cache_dir / f"{fund_code}_{fund_name}.csv"
    
    if force_full:
        print(f"强制重新抓取基金 {fund_code} ({fund_name}) 的全部数据...")
        fund_name, new_data = fetch_fund_data(fund_code)
        if new_data:
            # 更新文件名
            csv_file = cache_dir / f"{fund_code}_{fund_name}.csv"
            save_to_csv(new_data, csv_file, mode='w')
            print(f"数据已保存到 {csv_file}，共 {len(new_data)} 条记录")
        return csv_file, fund_name, len(new_data)
    
    # 检查现有数据
    existing_data, latest_date = load_existing_data(csv_file)
    
    if existing_data:
        print(f"发现现有数据文件 {csv_file}")
        print(f"现有记录: {len(existing_data)} 条，最新日期: {latest_date}")
        
        # 增量更新
        fund_name, new_data = fetch_fund_data(fund_code, since_date=latest_date)
        
        if new_data:
            # 数据按日期正序存储（最早在前），新数据追加到末尾
            all_data = existing_data + new_data
            save_to_csv(all_data, csv_file, mode='w')
            print(f"新增 {len(new_data)} 条记录，总计 {len(all_data)} 条")
        
        return csv_file, fund_name, len(existing_data) + len(new_data)
    else:
        # 全量抓取
        print(f"未找到数据文件，开始抓取基金 {fund_code} ({fund_name}) 的全部数据...")
        fund_name, new_data = fetch_fund_data(fund_code)
        if new_data:
            # 更新文件名
            csv_file = cache_dir / f"{fund_code}_{fund_name}.csv"
            save_to_csv(new_data, csv_file, mode='w')
            print(f"数据已保存到 {csv_file}，共 {len(new_data)} 条记录")
        return csv_file, fund_name, len(new_data)


# ============================================================
# 回撤计算模块
# ============================================================

def calc_ratio(peak, trough):
    """计算回撤幅度百分比"""
    return round((peak - trough) / peak * 100, 2)


def load_fund_data_for_analysis(csv_file):
    """
    读取基金净值数据用于分析，计算复权净值
    
    复权净值 = 单位净值 × 复权因子
    复权因子在每次分红时调整，反映分红再投资的效果
    """
    # 读取原始数据
    raw_data = []
    with open(csv_file, 'r', encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if len(row) >= 3:
                raw_data.append({
                    'date': row[0],
                    'nav': float(row[1]),      # 单位净值
                    'acc_nav': float(row[2])    # 累计净值
                })
    
    # 检测分红并计算复权因子
    # 分红检测：累计净值与单位净值差异增加时
    fund_data = []
    adj_factor = 1.0  # 复权因子
    prev_diff = 0
    
    for d in raw_data:
        curr_diff = d['acc_nav'] - d['nav']
        
        # 如果差异增加，说明有分红，调整复权因子
        if curr_diff > prev_diff + 0.0001:
            # 分红金额
            dividend_amount = curr_diff - prev_diff
            # 分红导致份额增加
            dividend_ratio = dividend_amount / d['nav']
            if dividend_ratio > 0.0001:
                # 复权因子调整：分红再投资后份额增加
                adj_factor *= (1 + dividend_ratio)
            prev_diff = curr_diff
        elif curr_diff < prev_diff - 0.0001:
            prev_diff = curr_diff
        
        # 复权净值 = 单位净值 × 复权因子
        adj_nav = d['nav'] * adj_factor
        
        fund_data.append({
            'date': d['date'],
            'lj_nav': d['acc_nav'],  # 保留累计净值用于显示
            'adj_nav': adj_nav        # 复权净值用于回撤计算
        })
    
    return fund_data


def calculate_drawdowns(fund_data, use_adj_nav=True):
    """
    计算历史回撤记录（使用复权净值）
    
    参数：
        fund_data: 基金数据
        use_adj_nav: 是否使用复权净值（默认True，与复权收益率一致）
    
    算法说明：
    1. 检测主要回撤：从历史高点开始的回撤
    2. 检测恢复过程中的局部回撤
    """
    if not fund_data:
        return []
    
    # 选择使用的净值字段
    nav_field = 'adj_nav' if use_adj_nav else 'lj_nav'
    
    date_to_idx = {d['date']: i for i, d in enumerate(fund_data)}
    drawdowns = []
    
    # 主要回撤：从历史高点开始的回撤
    peak_idx = 0
    trough_idx = 0
    
    for i in range(1, len(fund_data)):
        current_nav = fund_data[i][nav_field]
        peak_nav = fund_data[peak_idx][nav_field]
        
        # 净值创新高（>= 之前的高点）
        if current_nav >= peak_nav:
            # 记录之前的回撤
            if trough_idx > peak_idx:
                trough_nav = fund_data[trough_idx][nav_field]
                if peak_nav > trough_nav:
                    peak_date = fund_data[peak_idx]['date']
                    trough_date = fund_data[trough_idx]['date']
                    
                    # 找修复日期
                    recovery_date = None
                    recovery_nav = None
                    recovery_days = None
                    for j in range(trough_idx + 1, len(fund_data)):
                        if fund_data[j][nav_field] >= peak_nav:
                            recovery_date = fund_data[j]['date']
                            recovery_nav = fund_data[j][nav_field]
                            recovery_days = (datetime.strptime(recovery_date, '%Y-%m-%d') - 
                                            datetime.strptime(trough_date, '%Y-%m-%d')).days
                            break
                    
                    drawdown_days = (datetime.strptime(trough_date, '%Y-%m-%d') - 
                                    datetime.strptime(peak_date, '%Y-%m-%d')).days
                    
                    drawdowns.append({
                        'peak_date': peak_date,
                        'peak_nav': peak_nav,
                        'trough_date': trough_date,
                        'trough_nav': trough_nav,
                        'ratio': calc_ratio(peak_nav, trough_nav),
                        'drawdown_days': drawdown_days,
                        'recovery_date': recovery_date,
                        'recovery_nav': recovery_nav,
                        'recovery_days': recovery_days
                    })
            
            peak_idx = i
            trough_idx = i
        else:
            # 净值没有创新高，检查是否是新的低点
            if current_nav < fund_data[trough_idx][nav_field]:
                trough_idx = i
    
    # 记录当前未修复的回撤
    if trough_idx > peak_idx:
        peak_date = fund_data[peak_idx]['date']
        trough_date = fund_data[trough_idx]['date']
        peak_nav = fund_data[peak_idx][nav_field]
        trough_nav = fund_data[trough_idx][nav_field]
        
        drawdown_days = (datetime.strptime(trough_date, '%Y-%m-%d') - 
                        datetime.strptime(peak_date, '%Y-%m-%d')).days
        
        drawdowns.append({
            'peak_date': peak_date,
            'peak_nav': peak_nav,
            'trough_date': trough_date,
            'trough_nav': trough_nav,
            'ratio': calc_ratio(peak_nav, trough_nav),
            'drawdown_days': drawdown_days,
            'recovery_date': None,
            'recovery_nav': None,
            'recovery_days': None
        })
    
    # 检测恢复过程中的局部回撤
    for i, d in enumerate(drawdowns):
        if d['recovery_date']:
            # 在恢复过程中找局部回撤
            peak_i = date_to_idx[d['trough_date']]
            recovery_i = date_to_idx[d['recovery_date']]
            
            # 找这段时间内的局部高点和低点
            local_peak_idx = peak_i
            local_trough_idx = peak_i
            
            for j in range(peak_i + 1, recovery_i):
                current_nav = fund_data[j][nav_field]
                local_peak_nav = fund_data[local_peak_idx][nav_field]
                
                if current_nav >= local_peak_nav:
                    # 新的局部高点，记录之前的局部回撤
                    if local_trough_idx > local_peak_idx:
                        lp_date = fund_data[local_peak_idx]['date']
                        lt_date = fund_data[local_trough_idx]['date']
                        lp_nav = fund_data[local_peak_idx][nav_field]
                        lt_nav = fund_data[local_trough_idx][nav_field]
                        
                        if lp_nav > lt_nav:
                            lt_idx = local_trough_idx
                            # 找修复日期
                            rd = None
                            rn = None
                            rds = None
                            for k in range(lt_idx + 1, len(fund_data)):
                                if fund_data[k][nav_field] >= lp_nav:
                                    rd = fund_data[k]['date']
                                    rn = fund_data[k][nav_field]
                                    rds = (datetime.strptime(rd, '%Y-%m-%d') - 
                                           datetime.strptime(lt_date, '%Y-%m-%d')).days
                                    break
                            
                            dd_days = (datetime.strptime(lt_date, '%Y-%m-%d') - 
                                      datetime.strptime(lp_date, '%Y-%m-%d')).days
                            
                            drawdowns.append({
                                'peak_date': lp_date,
                                'peak_nav': lp_nav,
                                'trough_date': lt_date,
                                'trough_nav': lt_nav,
                                'ratio': calc_ratio(lp_nav, lt_nav),
                                'drawdown_days': dd_days,
                                'recovery_date': rd,
                                'recovery_nav': rn,
                                'recovery_days': rds
                            })
                    
                    local_peak_idx = j
                    local_trough_idx = j
                else:
                    if current_nav < fund_data[local_trough_idx][nav_field]:
                        local_trough_idx = j
    
    return drawdowns


def add_ranking(dropdowns, top_percent=10, max_display=20):
    """按回撤幅度添加排名，显示前 top_percent%，但最多显示 max_display 条"""
    sorted_by_ratio = sorted(dropdowns, key=lambda x: x['ratio'], reverse=True)
    total = len(sorted_by_ratio)
    top_n = max(1, int(total * top_percent / 100))
    # 如果前10%超过max_display条，只显示max_display条；否则显示全部前10%
    if top_n > max_display:
        top_n = max_display
    top_dropdowns = sorted_by_ratio[:top_n]
    for rank, d in enumerate(top_dropdowns, 1):
        d['rank'] = rank
    return top_dropdowns, total


def print_drawdowns(dropdowns, total_count=0, fund_name="", fund_code="", top_percent=10):
    """打印回撤记录表格（基于复权净值）"""
    sorted_by_date = sorted(dropdowns, key=lambda x: x['peak_date'])
    
    print("\n" + "=" * 130)
    print(f"{fund_name} ({fund_code}) 历史回撤记录（按时间排序，使用复权净值）")
    print("=" * 130)
    
    if total_count > len(dropdowns):
        # 计算实际显示比例
        actual_percent = round(len(dropdowns) / total_count * 100, 1)
        print(f"\n共 {total_count} 次回撤，显示前 {actual_percent}%（最多显示 20 条）:\n")
    else:
        print(f"\n共 {len(dropdowns)} 次回撤:\n")
    
    print(f"{'名次':>4} {'top%':>5} {'高点日期':<12} {'低点日期':<12} {'高点净值':<8} {'低点净值':<8} {'回撤幅度(%)':>10} {'回撤天数':>8} {'修复日期':<12} {'修复净值':<8} {'修复天数':>8}")
    print("-" * 126)
    
    for d in sorted_by_date:
        recovery_date = d.get('recovery_date', '-') or '-'
        recovery_nav = f"{d['recovery_nav']:<8.4f}" if d.get('recovery_nav') else f"{'-':<8}"
        recovery_days = f"{d['recovery_days']:>8}" if d.get('recovery_days') else f"{'-':>8}"
        drawdown_days = f"{d['drawdown_days']:>8}" if d.get('drawdown_days') else f"{'-':>8}"
        
        # 计算 top%：名次与总回撤记录数的百分比
        total = total_count if total_count > 0 else len(dropdowns)
        top_pct = round(d['rank'] / total * 100, 1) if total > 0 else 0
        
        print(f"{d['rank']:>4} {top_pct:>5.1f} {d['peak_date']:<12} {d['trough_date']:<12} {d['peak_nav']:<8.4f} {d['trough_nav']:<8.4f} {d['ratio']:>10.2f} {drawdown_days} {recovery_date:<12} {recovery_nav} {recovery_days}")


def print_current_status(fund_data, top_dropdowns):
    """打印当前回撤状态（使用复权净值）"""
    if not fund_data:
        return
    
    current = fund_data[-1]
    # 使用复权净值计算回撤
    historical_peak = max(fund_data, key=lambda x: x['adj_nav'])
    current_drawdown = calc_ratio(historical_peak['adj_nav'], current['adj_nav'])
    recovery_needed = round((historical_peak['adj_nav'] / current['adj_nav'] - 1) * 100, 2)
    
    # 计算当前回撤天数（日历天数）
    peak_dt = datetime.strptime(historical_peak['date'], '%Y-%m-%d')
    current_dt = datetime.strptime(current['date'], '%Y-%m-%d')
    drawdown_days = (current_dt - peak_dt).days
    
    print("\n" + "=" * 130)
    print("当前状态（基于复权净值）:")
    print(f"  历史最高点: {historical_peak['date']} - 复权净值 {historical_peak['adj_nav']:.4f}")
    print(f"  当前净值:   {current['date']} - 复权净值 {current['adj_nav']:.4f}")
    print(f"  当前回撤:   {current_drawdown}%")
    print(f"  回撤天数:   {drawdown_days} 天")
    print(f"  回本需涨幅: {recovery_needed}%")
    
    current_rank = next((d['rank'] for d in top_dropdowns 
                        if d['peak_date'] == historical_peak['date']), None)
    if current_rank:
        print(f"  历史排名:   第 {current_rank} 名")
    
    print("=" * 130)


def calculate_adjusted_nav(fund_data, csv_file):
    """
    计算复权收益率（假设分红全部再投资）
    
    复权净值 = 单位净值 × 复权因子
    复权因子在每次分红时调整
    
    返回: (复权收益率, 年化复权收益率, 分红列表)
    """
    # 重新读取CSV获取单位净值
    nav_data = []
    with open(csv_file, 'r', encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if len(row) >= 3:
                nav_data.append({
                    'date': row[0],
                    'nav': float(row[1]),      # 单位净值
                    'acc_nav': float(row[2])   # 累计净值
                })
    
    if len(nav_data) < 2:
        return 0, 0, 0, []
    
    # 检测分红：累计净值与单位净值差异增加时
    dividends = []
    prev_diff = 0
    
    for i in range(len(nav_data)):
        curr_diff = nav_data[i]['acc_nav'] - nav_data[i]['nav']
        
        # 如果差异增加了，说明有分红
        if curr_diff > prev_diff + 0.001:
            dividend_amount = curr_diff - prev_diff
            dividend_ratio = dividend_amount / nav_data[i]['nav']
            if dividend_ratio > 0.001:  # 分红比例 > 0.1%
                dividends.append({
                    'date': nav_data[i]['date'],
                    'nav': nav_data[i]['nav'],
                    'acc_nav': nav_data[i]['acc_nav'],
                    'dividend_amount': dividend_amount,
                    'dividend_ratio': dividend_ratio * 100  # 转换为百分比
                })
            prev_diff = curr_diff
        elif curr_diff < prev_diff - 0.001:
            prev_diff = curr_diff
    
    # 计算复权收益率
    shares = 1.0
    for div in dividends:
        shares *= (1 + div['dividend_ratio'] / 100)
    
    final_nav = nav_data[-1]['nav']
    final_value = shares * final_nav
    adjusted_return = (final_value - 1) * 100
    
    # 计算年化收益率
    first_dt = datetime.strptime(nav_data[0]['date'], '%Y-%m-%d')
    last_dt = datetime.strptime(nav_data[-1]['date'], '%Y-%m-%d')
    holding_years = (last_dt - first_dt).days / 365.25
    
    if holding_years > 0:
        annual_return = (final_value ** (1 / holding_years) - 1) * 100
    else:
        annual_return = 0
    
    return adjusted_return, annual_return, dividends


def save_dividends(dividends, fund_code, fund_name, cache_dir=None):
    """保存分红记录到CSV文件"""
    if not dividends:
        return None
    
    # 确定缓存目录
    if cache_dir is None:
        cache_dir = DEFAULT_CACHE_DIR
    else:
        cache_dir = Path(cache_dir)
    
    filename = cache_dir / f"{fund_code}_dividends.csv"
    
    with open(filename, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['分红日期', '单位净值', '累计净值', '分红金额(元/份)', '分红比例(%)'])
        for d in dividends:
            writer.writerow([
                d['date'],
                f"{d['nav']:.4f}",
                f"{d['acc_nav']:.4f}",
                f"{d['dividend_amount']:.4f}",
                f"{d['dividend_ratio']:.2f}"
            ])
    
    return filename


def print_return_analysis(fund_data, fund_name, fund_code, csv_file):
    """计算并打印收益分析"""
    if not fund_data or len(fund_data) < 2:
        return
    
    # 计算总收益率（累计净值）
    first = fund_data[0]
    last = fund_data[-1]
    total_return = (last['lj_nav'] / first['lj_nav'] - 1) * 100
    
    # 计算持有天数
    first_dt = datetime.strptime(first['date'], '%Y-%m-%d')
    last_dt = datetime.strptime(last['date'], '%Y-%m-%d')
    holding_days = (last_dt - first_dt).days
    holding_years = holding_days / 365.25
    
    # 计算年化收益率（累计净值）
    if holding_years > 0:
        annual_return = ((last['lj_nav'] / first['lj_nav']) ** (1 / holding_years) - 1) * 100
    else:
        annual_return = 0
    
    # 计算复权收益率（分红再投资）
    adj_return, adj_annual, dividends = calculate_adjusted_nav(fund_data, csv_file)
    
    # 保存分红记录（不显示）
    if dividends:
        save_dividends(dividends, fund_code, fund_name)
    
    print("\n" + "=" * 130)
    print("收益分析:")
    print(f"  起始日期:   {first['date']} - 累计净值 {first['lj_nav']:.4f}")
    print(f"  结束日期:   {last['date']} - 累计净值 {last['lj_nav']:.4f}")
    print(f"  持有时间:   {holding_days} 天 ({holding_years:.2f} 年)")
    
    if dividends:
        print(f"\n  累计净值收益率:   {total_return:.2f}% (年化 {annual_return:.2f}%)")
        print(f"  复权收益率:       {adj_return:.2f}% (年化 {adj_annual:.2f}%) ← 分红再投资")
        
        predict_annual = adj_annual
        print("\n  未来收益预测（基于复权年化收益率）:")
    else:
        print(f"\n  累计净值收益率:   {total_return:.2f}% (年化 {annual_return:.2f}%)")
        predict_annual = annual_return
        print("\n  未来收益预测（基于年化收益率）:")
    
    current_nav = last['lj_nav']
    
    for years in [5, 10, 20, 30]:
        if predict_annual > 0:
            future_nav = current_nav * ((1 + predict_annual / 100) ** years)
            future_return = (future_nav / current_nav - 1) * 100
            print(f"    {years:>2}年后: 净值 {future_nav:.4f}, 累计收益 {future_return:.2f}%")
        else:
            print(f"    {years:>2}年后: 年化收益率为负，无法预测")
            break
    
    # 计算历史各年度收益（使用复权净值，每行显示5年）
    print("\n  历史年度收益（按时间升序，基于复权净值）:")
    yearly_returns = {}
    for i in range(1, len(fund_data)):
        prev = fund_data[i-1]
        curr = fund_data[i]
        year = curr['date'][:4]
        if year not in yearly_returns:
            yearly_returns[year] = {'start_nav': curr['adj_nav'], 'end_nav': curr['adj_nav']}
        yearly_returns[year]['end_nav'] = curr['adj_nav']
    
    # 计算每年收益（使用复权净值）
    prev_year_end_nav = first['adj_nav']
    years_list = sorted(yearly_returns.keys())
    returns_list = []
    
    for year in years_list:
        year_end = yearly_returns[year]['end_nav']
        year_return = (year_end / prev_year_end_nav - 1) * 100
        returns_list.append((year, year_return))
        prev_year_end_nav = year_end
    
    # 每行显示5年
    for i in range(0, len(returns_list), 5):
        chunk = returns_list[i:i+5]
        line = "    " + "  ".join([f"{y}: {r:>7.2f}%" for y, r in chunk])
        print(line)
    
    print("=" * 130)


# ============================================================
# 主程序
# ============================================================

def main():
    # 默认参数
    fund_code = None
    top_percent = 10
    force_full = False
    
    # 解析命令行参数
    args = sys.argv[1:]
    
    for arg in args:
        if arg in ['--full', '-f']:
            force_full = True
        elif arg in ['--help', '-h']:
            print(__doc__)
            return
        elif arg.isdigit():
            num = int(arg)
            if num <= 100:
                top_percent = num
            else:
                fund_code = arg
        else:
            fund_code = arg
    
    # 检查是否指定了基金代码
    if not fund_code:
        print("错误: 请指定基金代码")
        print("\n使用方法:")
        print("    python3 fund_analyzer.py <基金代码> [显示百分比]")
        print("\n示例:")
        print("    python3 fund_analyzer.py 270042          # 分析广发纳斯达克100")
        print("    python3 fund_analyzer.py 161725 5         # 显示前5%回撤")
        print("    python3 fund_analyzer.py --full 270042    # 强制重新抓取")
        return
    
    print("=" * 90)
    print("基金净值数据分析工具")
    print("=" * 90)
    
    # 更新数据
    csv_file, fund_name, total_count = update_fund_data(fund_code, force_full)
    
    if total_count == 0:
        print("获取数据失败")
        return
    
    # 加载数据进行分析
    print(f"\n开始分析回撤数据...")
    fund_data = load_fund_data_for_analysis(csv_file)
    
    # 计算回撤
    all_dropdowns = calculate_drawdowns(fund_data)
    print(f"共发现 {len(all_dropdowns)} 次回撤")
    
    # 显示前 top_percent%
    top_dropdowns, total_count = add_ranking(all_dropdowns, top_percent)
    
    # 输出结果
    print_drawdowns(top_dropdowns, len(all_dropdowns), fund_name, fund_code, top_percent)
    print_current_status(fund_data, top_dropdowns)
    print_return_analysis(fund_data, fund_name, fund_code, csv_file)


if __name__ == "__main__":
    main()
