import type { GlobalThemeOverrides } from 'naive-ui'

// D-01 基线：主题一次性定死，组件内不写零散样式。
// 面板常驻宽度 360-480px，字号与控件高度按紧凑档设定。
export const themeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: '#2F6BFF',
    primaryColorHover: '#4A80FF',
    primaryColorPressed: '#2558D6',
    borderRadius: '6px',
    fontSize: '13px',
    heightSmall: '28px',
    heightMedium: '32px',
  },
  Button: {
    paddingSmall: '0 10px',
    fontWeight: '500',
  },
  Card: {
    paddingSmall: '12px 14px',
  },
  Tag: {
    heightSmall: '20px',
  },
}
