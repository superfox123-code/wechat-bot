import os
import json
import asyncio
import random
from datetime import datetime
from dotenv import load_dotenv
from openai import OpenAI
import requests

# 加载 .env（从上级目录）
load_dotenv("D:/superfox-aistudy/.env")

class WeChatBot:
    """企业微信机器人"""
    
    def __init__(self):
        self.llm = OpenAI(
            api_key=os.getenv("DEEPSEEK_API_KEY"),
            base_url="https://api.deepseek.com"
        )
        self.config_file = "config.json"
        self._ensure_config()
    
    def _ensure_config(self):
        """确保配置文件存在"""
        if not os.path.exists(self.config_file):
            default_config = {
                "webhook_url": "",  # 企业微信机器人 Webhook 地址
                "check_interval": 3600,  # 检查间隔（秒）
                "alert_threshold": 0.2,  # 告警阈值（20% 变化）
                "data_sources": {
                    "销售额": {
                        "type": "mock",
                        "params": {"min": 1000, "max": 5000}
                    },
                    "访问量": {
                        "type": "mock",
                        "params": {"min": 100, "max": 1000}
                    }
                }
            }
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(default_config, f, ensure_ascii=False, indent=2)
            print("⚠️ 请配置 config.json 中的 webhook_url")
    
    def load_config(self):
        with open(self.config_file, "r", encoding="utf-8") as f:
            return json.load(f)
    
    def fetch_mock_data(self, source_name, params):
        """生成模拟数据"""
        return {
            "value": random.randint(params.get("min", 0), params.get("max", 100)),
            "unit": "元" if "销售" in source_name else "次",
            "timestamp": datetime.now().isoformat()
        }
    
    def load_history(self, source_name):
        """加载历史数据"""
        history_file = f"history_{source_name}.json"
        if os.path.exists(history_file):
            with open(history_file, "r", encoding="utf-8") as f:
                return json.load(f)
        return []
    
    def save_history(self, source_name, data):
        """保存历史数据"""
        history_file = f"history_{source_name}.json"
        history = self.load_history(source_name)
        history.append(data)
        if len(history) > 100:
            history = history[-100:]
        with open(history_file, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    
    def detect_anomaly(self, current, history, threshold=0.2):
        """检测异常变化"""
        if len(history) < 2:
            return False, 0
        avg = sum([h["value"] for h in history[-5:]]) / min(len(history), 5)
        if avg == 0:
            return False, 0
        change_rate = (current["value"] - avg) / avg
        return abs(change_rate) > threshold, change_rate
    
    def generate_ai_insights(self, report_data):
        """使用 AI 生成洞察"""
        report_text = "\n".join([
            f"- {item['name']}: 当前值 {item['current']['value']}{item['current']['unit']}, "
            f"变化率 {item['change_rate']*100:.1f}%, "
            f"异常: {'⚠️ 是' if item['is_anomaly'] else '✅ 否'}"
            for item in report_data
        ])
        
        prompt = f"""
根据以下数据监控报告，生成一段简洁的分析洞察（100字以内）：

{report_text}

请给出：
1. 哪些指标值得关注
2. 是否存在潜在风险
3. 下一步行动建议
"""
        response = self.llm.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5
        )
        return response.choices[0].message.content
    
    def send_wechat(self, webhook_url, content):
        """发送企业微信消息"""
        headers = {"Content-Type": "application/json"}
        data = {
            "msgtype": "markdown",
            "markdown": {"content": content}
        }
        try:
            response = requests.post(webhook_url, json=data, headers=headers, timeout=10)
            if response.status_code == 200:
                result = response.json()
                if result.get("errcode") == 0:
                    return True, "发送成功"
            return False, f"发送失败: {response.text}"
        except Exception as e:
            return False, str(e)
    
    def format_report(self, report_data, insights):
        """格式化报告"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        message = f"""## 📊 数据监控报告

**时间**: {now}

### 📈 当前数据
"""
        for item in report_data:
            status = "🔴 异常" if item['is_anomaly'] else "🟢 正常"
            change = f"{item['change_rate']*100:+.1f}%" if item['change_rate'] != 0 else "持平"
            message += f"""
**{item['name']}**
- 当前值: {item['current']['value']} {item['current']['unit']}
- 变化: {change}
- 状态: {status}
"""
        message += f"""
### 💡 AI 洞察
{insights}

---
*报告由 AI 智能监控系统自动生成*
"""
        return message
    
    async def run_once(self):
        """执行一次监控"""
        print(f"\n🔄 执行监控... {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        config = self.load_config()
        webhook_url = config.get("webhook_url")
        
        if not webhook_url:
            print("⚠️ 请先配置 config.json 中的 webhook_url")
            return
        
        report_data = []
        for name, source in config.get("data_sources", {}).items():
            current = self.fetch_mock_data(name, source["params"])
            history = self.load_history(name)
            self.save_history(name, current)
            is_anomaly, change_rate = self.detect_anomaly(
                current, history, threshold=source.get("threshold", 0.2)
            )
            report_data.append({
                "name": name,
                "current": current,
                "history_count": len(history),
                "is_anomaly": is_anomaly,
                "change_rate": change_rate
            })
        
        insights = self.generate_ai_insights(report_data)
        message = self.format_report(report_data, insights)
        success, msg = self.send_wechat(webhook_url, message)
        
        if success:
            print("✅ 报告已发送到企业微信")
        else:
            print(f"❌ 发送失败: {msg}")
        
        # 如果有异常，单独发送告警
        anomalies = [item for item in report_data if item['is_anomaly']]
        if anomalies:
            alert = "## 🚨 异常告警\n\n以下指标出现异常波动：\n"
            for item in anomalies:
                alert += f"\n- **{item['name']}**: 变化 {item['change_rate']*100:.1f}%"
            await asyncio.sleep(2)
            self.send_wechat(webhook_url, alert)
            print("🚨 异常告警已发送")

async def main():
    bot = WeChatBot()
    while True:
        print("\n" + "=" * 60)
        print("🤖 企业微信监控机器人")
        print("=" * 60)
        print("命令：")
        print("  /run → 立即执行一次监控")
        print("  /config → 查看配置")
        print("  /quit → 退出")
        print("-" * 60)
        cmd = input("\n请输入: ").strip()
        if cmd == "/quit":
            print("👋 再见！")
            break
        elif cmd == "/run":
            await bot.run_once()
        elif cmd == "/config":
            config = bot.load_config()
            print("\n📋 当前配置：")
            print(json.dumps(config, ensure_ascii=False, indent=2))
        else:
            print("⚠️ 未知命令")

if __name__ == "__main__":
    asyncio.run(main())