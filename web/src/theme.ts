import type { GlobalThemeOverrides } from 'naive-ui'

// D-01 基线：主题一次性定死，组件内不写零散样式。
// 工作台 1:1 复刻后切到官网深色（色值见 docs/R1-UI-REPLICA.md §2）。
// 面板常驻宽度 360-480px，字号与控件高度按紧凑档设定。
export const themeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: '#503BE3',
    primaryColorHover: '#6C5AF0',
    primaryColorPressed: '#4331C4',
    infoColor: '#503BE3',
    successColor: '#3FDD78',
    warningColor: '#F9CF00',
    errorColor: '#FF3E3E',
    bodyColor: '#000000',
    cardColor: '#1B1D20',
    modalColor: '#1B1D20',
    popoverColor: '#27292C',
    inputColor: 'rgba(255,255,255,0.05)',
    textColorBase: '#F2F2F2',
    textColor1: '#FAFAFA',
    textColor2: '#CCCCCC',
    textColor3: '#999999',
    borderColor: 'rgba(255,255,255,0.1)',
    borderRadius: '8px',
    fontSize: '12px',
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
