import { useEffect, useState } from 'react'
import { getSettings, updateSettings } from '../api'

// 설정 항목 정의. key 는 API 필드명과 같다.
const FIELDS = [
  {
    key: 'silence_sec',
    name: '녹화 종료 대기 시간',
    desc: '마지막 움직임 이후 이 시간(초) 동안 정지가 이어지면 녹화를 종료하고 로그를 남깁니다. (변경 즉시 반영)',
    fallback: { value: 30, min: 3, max: 600 },
  },
  {
    key: 'max_session_sec',
    name: '녹화 최대 길이',
    desc: '움직임이 끊이지 않아도 녹화가 이 시간(초)에 도달하면 끊어서 로그를 남기고, 움직임이 이어지면 바로 새 녹화를 시작합니다. (변경 즉시 반영)',
    fallback: { value: 60, min: 10, max: 600 },
  },
]

export default function SettingsPage() {
  const [values, setValues] = useState(
    Object.fromEntries(FIELDS.map(f => [f.key, f.fallback.value]))
  )
  const [bounds, setBounds] = useState(
    Object.fromEntries(FIELDS.map(f => [f.key, { min: f.fallback.min, max: f.fallback.max }]))
  )
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [savedMsg, setSavedMsg] = useState('')

  const applyResponse = (d) => {
    setValues(v => {
      const next = { ...v }
      FIELDS.forEach(f => { if (d[f.key] != null) next[f.key] = d[f.key] })
      return next
    })
    setBounds(b => {
      const next = { ...b }
      FIELDS.forEach(f => {
        if (d[`${f.key}_min`] != null && d[`${f.key}_max`] != null) {
          next[f.key] = { min: d[`${f.key}_min`], max: d[`${f.key}_max`] }
        }
      })
      return next
    })
  }

  useEffect(() => {
    getSettings()
      .then(applyResponse)
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [])

  const save = async () => {
    const payload = {}
    for (const f of FIELDS) {
      const v = Number(values[f.key])
      const { min, max } = bounds[f.key]
      if (!Number.isFinite(v) || v < min || v > max) {
        setSavedMsg(`${f.name}: ${min}~${max}초 사이로 입력하세요.`)
        return
      }
      payload[f.key] = v
    }
    setSaving(true)
    setSavedMsg('')
    try {
      const d = await updateSettings(payload)
      applyResponse(d)
      setSavedMsg('저장됨')
    } catch (e) {
      console.error(e)
      setSavedMsg('저장 실패')
    } finally {
      setSaving(false)
    }
  }

  const setValue = (key, v) => setValues(prev => ({ ...prev, [key]: v }))

  return (
    <div className="page settings-page">
      <div className="page-header">
        <h1>설정</h1>
      </div>

      {loading ? (
        <div className="list-loading">불러오는 중...</div>
      ) : (
        <div className="settings-card">
          {FIELDS.map(f => (
            <div className="setting-row" key={f.key}>
              <div className="setting-label">
                <div className="setting-name">{f.name}</div>
                <div className="setting-desc">{f.desc}</div>
              </div>
              <div className="setting-control">
                <input
                  type="range"
                  min={bounds[f.key].min}
                  max={bounds[f.key].max}
                  step="1"
                  value={values[f.key]}
                  onChange={e => setValue(f.key, Number(e.target.value))}
                  className="setting-slider"
                />
                <div className="setting-number-wrap">
                  <input
                    type="number"
                    min={bounds[f.key].min}
                    max={bounds[f.key].max}
                    value={values[f.key]}
                    onChange={e => setValue(f.key, e.target.value)}
                    className="setting-number"
                  />
                  <span className="setting-unit">초</span>
                </div>
              </div>
            </div>
          ))}

          <div className="setting-actions">
            <button className="btn-primary" onClick={save} disabled={saving}>
              {saving ? '저장 중...' : '저장'}
            </button>
            {savedMsg && <span className="setting-msg">{savedMsg}</span>}
          </div>
        </div>
      )}
    </div>
  )
}
