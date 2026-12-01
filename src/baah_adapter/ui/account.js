var __AUTO_MAS_PLUGIN_MODULE__ = (function () {
  const { vue, antd, ui } = globalThis.__AUTO_MAS_HOST__
  const { defineComponent, h, ref, reactive, computed, watch, onMounted } = vue
  const TextArea = antd.Textarea || antd.Input.TextArea

  function readTags(encoded) {
    if (!encoded) return []
    try {
      const value = JSON.parse(encoded)
      return Array.isArray(value) ? value : []
    } catch {
      // 旧版 Info.Tag 也可能是生成标签失败的错误文本。
      return []
    }
  }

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
        Name: '',
        Status: true,
        RemainedDay: -1,
        Notes: '',
        ConfigName: '',
        ActivityLineType: 'CN',
      })

      const disabled = computed(() => updating.value || panel.locked.value || panel.busy.value)
      const infoValues = computed(() => panel.values.value.Info || {})
      const dataValues = computed(() => panel.values.value.Data || {})
      const tags = computed(() => readTags(infoValues.value.Tag))
      const lastProxyDate = computed(() => formatProxyDate(dataValues.value.LastProxyDate || ''))
      const proxyTimes = computed(() => String(dataValues.value.ProxyTimes ?? 0))

      function syncDraft() {
        const info = infoValues.value
        draft.Name = info.Name ?? ''
        draft.Status = Boolean(info.Status)
        draft.RemainedDay = info.RemainedDay ?? -1
        draft.Notes = info.Notes ?? ''
        draft.ConfigName = info.ConfigName ?? ''
        draft.ActivityLineType = info.ActivityLineType ?? 'CN'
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
        if (field === 'Name') {
          if (!String(value ?? '').trim()) {
            draft.Name = info.Name ?? ''
            return
          }
        } else if (field === 'Status') {
          value = Boolean(value)
        } else if (field === 'RemainedDay') {
          value = value === '' || value === null || value === undefined ? -1 : Number(value)
          if (Number.isNaN(value) || value < -1 || value > 9999) {
            draft.RemainedDay = info.RemainedDay ?? -1
            return
          }
        } else if (field === 'ConfigName') {
          if (!configOptions.value.some(item => item.value === value)) {
            draft.ConfigName = info.ConfigName ?? ''
            return
          }
        }

        if (value === info[field]) return
        updating.value = true
        errorMsg.value = ''
        try {
          const result = await panel.saveConfig([{ group: 'Info', field, value }])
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
          { value: true, label: t('Info.Status.options.on') },
          { value: false, label: t('Info.Status.options.off') },
        ]
        const activityOptions = [
          { value: 'CN', label: t('Info.ActivityLineType.options.CN') },
          { value: 'JP', label: t('Info.ActivityLineType.options.JP') },
          { value: 'Globle', label: t('Info.ActivityLineType.options.Globle') },
        ]
        const configSelectOptions =
          draft.ConfigName && !configOptions.value.some(item => item.value === draft.ConfigName)
            ? [{ label: draft.ConfigName, value: draft.ConfigName }, ...configOptions.value]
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
                                    { label: t('Info.Name.label'), required: true },
                                    {
                                      default: () =>
                                        h(antd.Input, {
                                          size: 'large',
                                          value: draft.Name,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.Name = v
                                          },
                                          onBlur: () => void saveField('Name', draft.Name),
                                          onPressEnter: () => void saveField('Name', draft.Name),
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
                                    { label: t('Info.Status.label') },
                                    {
                                      default: () =>
                                        h(antd.Select, {
                                          size: 'large',
                                          value: draft.Status,
                                          disabled: disabled.value,
                                          options: statusOptions,
                                          onChange: v => {
                                            draft.Status = v
                                            void saveField('Status', v)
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
                                    { label: t('Info.RemainedDay.label') },
                                    {
                                      default: () =>
                                        h(antd.InputNumber, {
                                          size: 'large',
                                          class: 'baah-full-width',
                                          min: -1,
                                          max: 9999,
                                          value: draft.RemainedDay,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.RemainedDay = v
                                          },
                                          onChange: v => void saveField('RemainedDay', v),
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
                                    { label: t('Info.Notes.label') },
                                    {
                                      default: () =>
                                        h(TextArea, {
                                          rows: 2,
                                          value: draft.Notes,
                                          disabled: disabled.value,
                                          'onUpdate:value': v => {
                                            draft.Notes = v
                                          },
                                          onBlur: () => void saveField('Notes', draft.Notes),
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
                        { label: t('Info.ConfigName.label'), class: 'baah-config-item' },
                        {
                          default: () => [
                            h('div', { class: 'baah-config-choose' }, [
                              h(antd.Select, {
                                size: 'large',
                                class: 'baah-config-select',
                                showSearch: true,
                                placeholder: t('panel.configPlaceholder'),
                                value: draft.ConfigName || undefined,
                                disabled: disabled.value,
                                options: configSelectOptions,
                                onDropdownVisibleChange: open => {
                                  if (open) void refreshNames()
                                },
                                onChange: v => {
                                  draft.ConfigName = v ?? ''
                                  void saveField('ConfigName', draft.ConfigName)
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
                            tags.value.length > 0
                              ? h(
                                  'div',
                                  { class: 'baah-tags', 'aria-live': 'polite' },
                                  tags.value.map((tag, idx) =>
                                    h(
                                      antd.Tag,
                                      { key: idx, color: tag.color || undefined },
                                      { default: () => tag.text }
                                    )
                                  )
                                )
                              : null,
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
                                      label: t('Info.ActivityLineType.label'),
                                      extra: t('Info.ActivityLineType.tip'),
                                    },
                                    {
                                      default: () =>
                                        h(antd.Select, {
                                          size: 'large',
                                          value: draft.ActivityLineType,
                                          disabled: disabled.value,
                                          options: activityOptions,
                                          onChange: v => {
                                            draft.ActivityLineType = v
                                            void saveField('ActivityLineType', v)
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
