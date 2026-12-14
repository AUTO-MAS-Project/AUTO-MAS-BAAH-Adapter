var __AUTO_MAS_PLUGIN_MODULE__ = (function () {
  const { vue, antd, ui } = globalThis.__AUTO_MAS_HOST__
  const { defineComponent, h, ref, reactive, computed, watch, onMounted } = vue
  const TextArea = antd.Textarea || antd.Input.TextArea

  function formatProxyDate(date) {
    if (!date) return ''
    // 代理按东四区游戏日结算；不同系统时区均展示同一个日期。
    return date.includes('T')
      ? new Date(Date.parse(date) + 4 * 3600000).toISOString().slice(0, 10)
      : date
  }

  return defineComponent({
    name: 'BaahAccountPanel',
    props: {
      panel: { type: Object, required: true },
    },
    setup(props) {
      const panel = props.panel
      const scriptId = panel.target.scriptId
      const updating = ref(false)
      const errorMsg = ref('')
      const configOptions = ref([])
      let optionsVersion = 0

      const draft = reactive({
        name: '',
        enabled: true,
        remained_day: -1,
        notes: '',
        config_name: '',
        activity_line_type: 'CN',
      })

      const disabled = computed(() => updating.value || panel.locked.value || panel.busy.value)
      const infoValues = computed(() => panel.values.value.info || {})
      const dataValues = computed(() => panel.values.value.Data || {})
      const lastProxyDate = computed(() => formatProxyDate(dataValues.value.LastProxyDate || ''))
      const proxyTimes = computed(() => String(dataValues.value.ProxyTimes ?? 0))

      function syncDraft() {
        const info = infoValues.value
        draft.name = info.name ?? ''
        draft.enabled = Boolean(info.enabled)
        draft.remained_day = info.remained_day ?? -1
        draft.notes = info.notes ?? ''
        draft.config_name = info.config_name ?? ''
        draft.activity_line_type = info.activity_line_type ?? 'CN'
      }

      watch([infoValues, () => panel.configRevision.value], syncDraft, {
        immediate: true,
        deep: true,
      })

      async function request(method, path, body) {
        const response = await panel.request(method, path, body)
        if (!response.ok || response.data?.code !== 200) {
          throw new Error(response.data?.message || 'HTTP ' + response.status)
        }
        return response.data
      }

      async function refreshNames() {
        const version = ++optionsVersion
        try {
          const response = await request(
            'GET',
            '/config-names?scriptId=' + encodeURIComponent(scriptId)
          )
          if (version === optionsVersion) {
            configOptions.value = (response.data || []).map(item => ({
              label: item.label,
              value: item.value,
            }))
          }
        } catch (error) {
          if (version === optionsVersion) errorMsg.value = error.message
        }
      }

      async function saveField(field, rawValue) {
        const info = infoValues.value
        let value = rawValue
        if (field === 'name') {
          if (!String(value ?? '').trim()) {
            draft.name = info.name ?? ''
            return
          }
        } else if (field === 'enabled') {
          value = Boolean(value)
        } else if (field === 'remained_day') {
          value = value === '' || value === null || value === undefined ? -1 : Number(value)
          if (Number.isNaN(value) || value < -1 || value > 9999) {
            draft.remained_day = info.remained_day ?? -1
            return
          }
        } else if (field === 'config_name') {
          if (!configOptions.value.some(item => item.value === value)) {
            draft.config_name = info.config_name ?? ''
            return
          }
        }

        if (value === info[field]) return
        updating.value = true
        errorMsg.value = ''
        try {
          const result = await panel.saveConfig([{ group: 'info', field, value }])
          if (!result.ok) throw new Error(result.message)
        } catch (error) {
          syncDraft()
          errorMsg.value = error.message
        } finally {
          updating.value = false
        }
      }

      async function generate() {
        updating.value = true
        errorMsg.value = ''
        try {
          const { configName } = await request('POST', '/config/create-recommended', { scriptId })
          ++optionsVersion
          if (!configOptions.value.some(item => item.value === configName)) {
            configOptions.value = [...configOptions.value, { label: configName, value: configName }]
          }
          panel.notify('success', panel.t('panel.created', { name: configName }))
        } catch (error) {
          errorMsg.value = error.message
        } finally {
          updating.value = false
        }
      }

      onMounted(() => {
        void refreshNames()
      })

      return () => {
        const t = panel.t
        const statusOptions = [
          { value: true, label: t('info.enabled.options.on') },
          { value: false, label: t('info.enabled.options.off') },
        ]
        const activityOptions = [
          { value: 'CN', label: t('info.activity_line_type.options.CN') },
          { value: 'JP', label: t('info.activity_line_type.options.JP') },
          { value: 'Globle', label: t('info.activity_line_type.options.Globle') },
        ]
        const configSelectOptions =
          draft.config_name && !configOptions.value.some(item => item.value === draft.config_name)
            ? [{ label: draft.config_name, value: draft.config_name }, ...configOptions.value]
            : configOptions.value

        return h('div', { class: 'baah-account-panel' }, [
          h(
            ui.SectionCard,
            { variant: 'plain', title: t('panel.basic') },
            {
              default: () => [
                errorMsg.value
                  ? h(antd.Alert, {
                      type: 'error',
                      showIcon: true,
                      message: errorMsg.value,
                      class: 'baah-account-alert',
                    })
                  : null,
                h(
                  antd.Form,
                  { layout: 'vertical', disabled: disabled.value },
                  {
                    default: () => [
                      h(
                        antd.Row,
                        { gutter: 24 },
                        {
                          default: () => [
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: t('info.name.label'), required: true },
                                    {
                                      default: () =>
                                        h(antd.Input, {
                                          size: 'large',
                                          value: draft.name,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.name = v
                                          },
                                          onBlur: () => void saveField('name', draft.name),
                                          onPressEnter: () => void saveField('name', draft.name),
                                        }),
                                    }
                                  ),
                              }
                            ),
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: t('info.enabled.label') },
                                    {
                                      default: () =>
                                        h(antd.Select, {
                                          size: 'large',
                                          value: draft.enabled,
                                          disabled: disabled.value,
                                          options: statusOptions,
                                          onChange: v => {
                                            draft.enabled = v
                                            void saveField('enabled', v)
                                          },
                                        }),
                                    }
                                  ),
                              }
                            ),
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: t('info.remained_day.label') },
                                    {
                                      default: () =>
                                        h(antd.InputNumber, {
                                          size: 'large',
                                          class: 'baah-full-width',
                                          min: -1,
                                          max: 9999,
                                          value: draft.remained_day,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.remained_day = v
                                          },
                                          onChange: v => void saveField('remained_day', v),
                                        }),
                                    }
                                  ),
                              }
                            ),
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: t('info.notes.label') },
                                    {
                                      default: () =>
                                        h(TextArea, {
                                          rows: 2,
                                          value: draft.notes,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.notes = v
                                          },
                                          onBlur: () => void saveField('notes', draft.notes),
                                        }),
                                    }
                                  ),
                              }
                            ),
                          ],
                        }
                      ),
                      h(
                        antd.FormItem,
                        { label: t('info.config_name.label'), class: 'baah-config-item' },
                        {
                          default: () => [
                            h('div', { class: 'baah-config-choose' }, [
                              h(antd.Select, {
                                size: 'large',
                                class: 'baah-config-select',
                                showSearch: true,
                                placeholder: t('panel.configPlaceholder'),
                                value: draft.config_name || undefined,
                                disabled: disabled.value,
                                options: configSelectOptions,
                                onDropdownVisibleChange: open => {
                                  if (open) void refreshNames()
                                },
                                onChange: v => {
                                  draft.config_name = v ?? ''
                                  void saveField('config_name', draft.config_name)
                                },
                              }),
                              h(
                                antd.Button,
                                {
                                  size: 'large',
                                  disabled: disabled.value,
                                  loading: updating.value,
                                  onClick: () => void generate(),
                                },
                                { default: () => t('panel.generate') }
                              ),
                            ]),
                            h('div', { class: 'baah-hint' }, t('panel.templateHint')),
                            h('div', { class: 'baah-hint' }, t('panel.sourceHint')),
                          ],
                        }
                      ),
                      h(
                        antd.Row,
                        { gutter: 24 },
                        {
                          default: () => [
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: t('Data.LastProxyDate.label') },
                                    {
                                      default: () =>
                                        h(
                                          'div',
                                          { class: 'baah-stat-value' },
                                          lastProxyDate.value || '—'
                                        ),
                                    }
                                  ),
                              }
                            ),
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    { label: t('Data.ProxyTimes.label') },
                                    {
                                      default: () =>
                                        h('div', { class: 'baah-stat-value' }, proxyTimes.value),
                                    }
                                  ),
                              }
                            ),
                          ],
                        }
                      ),
                      h(
                        antd.Row,
                        { gutter: 24 },
                        {
                          default: () => [
                            h(
                              antd.Col,
                              { xs: 24, md: 12 },
                              {
                                default: () =>
                                  h(
                                    antd.FormItem,
                                    {
                                      label: t('info.activity_line_type.label'),
                                      extra: t('info.activity_line_type.tip'),
                                    },
                                    {
                                      default: () =>
                                        h(antd.Select, {
                                          size: 'large',
                                          value: draft.activity_line_type,
                                          disabled: disabled.value,
                                          options: activityOptions,
                                          onChange: v => {
                                            draft.activity_line_type = v
                                            void saveField('activity_line_type', v)
                                          },
                                        }),
                                    }
                                  ),
                              }
                            ),
                          ],
                        }
                      ),
                    ],
                  }
                ),
              ],
            }
          ),
        ])
      }
    },
  })
})()
