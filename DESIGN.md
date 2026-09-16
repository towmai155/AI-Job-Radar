---
name: AI Job Radar Console
description: A dense local operations console for controlled job-search automation.
colors:
  canvas: "#050711"
  sidebar: "#080b16"
  surface: "#0d1221"
  surface-raised: "#12182b"
  border: "#202941"
  text: "#eef2ff"
  text-muted: "#8d97ad"
  primary: "#5965f3"
  success: "#20c77a"
  warning: "#f5a524"
  danger: "#ef476f"
typography:
  body:
    fontFamily: "IBM Plex Sans Variable, Noto Sans SC, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "normal"
  heading:
    fontFamily: "IBM Plex Sans Variable, Noto Sans SC, sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "normal"
rounded:
  sm: "6px"
  md: "10px"
  lg: "14px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.text}"
    rounded: "{rounded.sm}"
    padding: "10px 16px"
  field:
    backgroundColor: "{colors.canvas}"
    textColor: "{colors.text}"
    borderColor: "{colors.border}"
    rounded: "{rounded.sm}"
    padding: "10px 12px"
---

# Design System: AI Job Radar Console

## 1. Overview

**Creative North Star: "Midnight Operations Deck"**

界面像求职自动化程序的长期运行舱：深色、紧凑、平静，关键信号使用有限的靛蓝、绿色和警告色。设计服务于持续操作，不承担品牌展示任务。它明确拒绝浅色杂志式首页、营销落地页、暖色纸张风格和通用 AI Dashboard。

**Key Characteristics:**
- 常驻侧边栏与全局运行状态
- 分层而不漂浮的深色表面
- 高密度筛选和清晰的批量动作
- 紧凑、可扫描的数据与日志

## 2. Colors

接近午夜蓝黑的中性层级承载绝大多数界面，靛蓝只用于当前选择与主操作。

### Primary
- **Control Indigo**：主按钮、选中导航和焦点状态。

### Secondary
- **Running Green**：在线、完成和健康状态。

### Tertiary
- **Attention Amber**：等待确认与需要人工处理的状态。

### Neutral
- **Night Canvas**：应用背景。
- **Instrument Surface**：表单、表格和工作面板。
- **Quiet Border**：区域分隔，不用于装饰。

**The Signal Rarity Rule.** 高饱和颜色只表达动作或状态，不能填满非交互区域。

## 3. Typography

**Display Font:** IBM Plex Sans Variable（Noto Sans SC 后备）
**Body Font:** IBM Plex Sans Variable（Noto Sans SC 后备）

**Character:** 单一技术型无衬线字体维持工具感，数字使用等宽数字特性；不使用展示字体制造戏剧性。

### Hierarchy
- **Headline**（600，20px，1.3）：页面标题。
- **Title**（600，16px，1.4）：面板与分组标题。
- **Body**（400，14px，1.5）：控件、数据和说明。
- **Label**（500，12px，1.4）：字段、状态和辅助信息。

**The Dense Calm Rule.** 信息可以密集，但字号层级不超过四级，同一区域最多一个视觉主角。

## 4. Elevation

系统默认扁平，通过相邻表面的明度差和细分隔线表达层级。阴影只用于弹窗或真正脱离文档流的浮层。

**The Flat-By-Default Rule.** 面板不同时叠加边框与大面积柔和阴影。

## 5. Components

### Buttons
- **Shape:** 紧凑圆角（6px）。
- **Primary:** Control Indigo 与高对比文本，最小高度 40px。
- **Hover / Focus:** 明度变化和清晰焦点环，反馈不超过 200ms。
- **Secondary / Ghost:** 使用表面色或透明背景，保持同一高度与圆角。

### Chips
- **Style:** 小型状态底色、短文本、完整语义颜色。
- **State:** 选中状态同时使用图标或文字，不只依赖颜色。

### Cards / Containers
- **Corner Style:** 克制圆角（10–14px）。
- **Background:** Instrument Surface 与 Raised Surface。
- **Shadow Strategy:** 默认无阴影。
- **Border:** Quiet Border 只用于结构分区。
- **Internal Padding:** 16–24px。

### Inputs / Fields
- **Style:** 深色输入底、可见边框、6px 圆角。
- **Focus:** Control Indigo 焦点环。
- **Error / Disabled:** 就地显示错误；禁用态降低对比并保留文本可读性。

### Navigation
- **Style:** 桌面端常驻左栏，当前模块有靛蓝图标和深色选中面；窄屏折叠为可横向滚动的模块条。

### Search Command Surface

关键词、城市、经验、学历、薪资与批量关键词集中在同一操作面，主搜索、批量搜索和智能投递按风险与频率区分。

## 6. Do's and Don'ts

### Do:
- **Do** 让岗位搜索、当前运行状态和批量操作在首屏可见。
- **Do** 使用固定侧边栏承载完整工作流，并为每个项目提供真实内容。
- **Do** 为不可逆外部动作保留明确确认。

### Don't:
- **Don't** 回到浅色杂志式首页、营销落地页或暖色纸张风格。
- **Don't** 使用巨型口号或由相同卡片组成的通用 AI Dashboard。
- **Don't** 使用装饰性渐变、玻璃拟态、霓虹光晕或无意义动效。
- **Don't** 用只改变颜色的方式表达关键状态。
