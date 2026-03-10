import { useState, useEffect, useRef } from 'react'
import {
  BarChart2, Handshake, TrendingUp, Globe, Diamond, PenTool,
  ChevronLeft, ChevronRight, Download, Mic, Loader2, CheckCircle2,
  AlertCircle, Brain, Search, Database, FileText, Sparkles,
  ChevronDown, X
} from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import './App.css'

const API = ''

const ICONS = {
  'bar-chart-2': BarChart2, 'handshake': Handshake, 'trending-up': TrendingUp,
  'globe': Globe, 'diamond': Diamond, 'pen-tool': PenTool,
  'brain': Brain, 'search': Search, 'database': Database,
  'file-text': FileText, 'loader': Loader2,
}

export default function App() {
  const [presentations, setPresentations] = useState([])
  const [selected, setSelected] = useState(null)
  const [customQuery, setCustomQuery] = useState('')
  const [pastedReport, setPastedReport] = useState('')
  const [showPaste, setShowPaste] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [steps, setSteps] = useState([])
  const [genieSteps, setGenieSteps] = useState([])
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [currentSlide, setCurrentSlide] = useState(0)
  const resultRef = useRef(null)

  useEffect(() => {
    fetch(`${API}/api/presentations`).then(r => r.json()).then(setPresentations)
  }, [])

  const generate = () => {
    if (!selected) return
    if (selected === 'custom' && !customQuery.trim() && !pastedReport.trim()) return

    setGenerating(true)
    setSteps([])
    setGenieSteps([])
    setError(null)
    setResult(null)
    setCurrentSlide(0)

    const body = JSON.stringify({
      presentation_id: selected,
      custom_query: customQuery,
      pasted_report: pastedReport,
    })

    fetch(`${API}/api/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
    }).then(response => {
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      function read() {
        reader.read().then(({ done, value }) => {
          if (done) { setGenerating(false); return }
          buffer += decoder.decode(value, { stream: true })
          const lines = buffer.split('\n')
          buffer = lines.pop() || ''

          let eventType = ''
          for (const line of lines) {
            if (line.startsWith('event: ')) {
              eventType = line.slice(7)
            } else if (line.startsWith('data: ')) {
              try {
                const data = JSON.parse(line.slice(6))
                handleSSE(eventType, data)
              } catch {}
            }
          }
          read()
        })
      }
      read()
    }).catch(e => {
      setError(e.message)
      setGenerating(false)
    })
  }

  const handleSSE = (event, data) => {
    if (event === 'step') {
      setSteps(prev => {
        const existing = prev.findIndex(s => s.id === data.id)
        if (existing >= 0) {
          const updated = [...prev]
          updated[existing] = data
          return updated
        }
        return [...prev, data]
      })
    } else if (event === 'genie_step') {
      setGenieSteps(prev => [...prev, data])
    } else if (event === 'error') {
      setError(data.message)
      setGenerating(false)
    } else if (event === 'complete') {
      setResult(data)
      setGenerating(false)
      setTimeout(() => resultRef.current?.scrollIntoView({ behavior: 'smooth' }), 300)
    }
  }

  const slides = result?.slides?.slides || []
  const canGenerate = selected && (selected !== 'custom' || customQuery.trim() || pastedReport.trim())

  return (
    <div className="app">
      {/* ── NAV ─────────────────────── */}
      <nav className="nav">
        <div className="nav-inner">
          <div className="nav-brand">
            <Sparkles size={20} />
            <span className="brand-text">Deep Research</span>
            <span className="brand-arrow">→</span>
            <span className="brand-accent">Executive Deck</span>
          </div>
          <div className="nav-badge">Genie + Claude</div>
        </div>
      </nav>

      {/* ── HERO ────────────────────── */}
      <section className="hero">
        <motion.h1 initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }}>
          Turn Research into Presentations
        </motion.h1>
        <motion.p initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, delay: 0.1 }}>
          Choose a presentation type. Genie analyses your investment banking data,<br />Claude designs the slides with speaker notes.
        </motion.p>
      </section>

      <div className="container">
        {/* ── CARDS ───────────────────── */}
        <div className="section-label">Select a presentation</div>
        <div className="card-grid">
          {presentations.map((p, i) => {
            const Icon = ICONS[p.icon] || BarChart2
            return (
              <motion.div
                key={p.id}
                className={`pres-card ${selected === p.id ? 'selected' : ''}`}
                onClick={() => setSelected(p.id)}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.3, delay: i * 0.05 }}
                whileHover={{ y: -4 }}
              >
                <div className="card-icon-wrap">
                  <Icon size={24} />
                </div>
                <div className="card-body">
                  <div className="card-title">{p.title}</div>
                  <div className="card-desc">{p.desc}</div>
                </div>
                {selected === p.id && (
                  <motion.div className="card-check" initial={{ scale: 0 }} animate={{ scale: 1 }}>
                    <CheckCircle2 size={20} />
                  </motion.div>
                )}
              </motion.div>
            )
          })}
        </div>

        {/* ── CUSTOM QUERY ───────────── */}
        <AnimatePresence>
          {selected === 'custom' && (
            <motion.div className="custom-section" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }}>
              <textarea
                value={customQuery}
                onChange={e => setCustomQuery(e.target.value)}
                placeholder="e.g. Compare the top 5 technology companies by valuation and identify the best acquisition target …"
                rows={4}
              />
            </motion.div>
          )}
        </AnimatePresence>

        {/* ── PASTE TOGGLE ───────────── */}
        <div className="paste-toggle" onClick={() => setShowPaste(!showPaste)}>
          <ChevronDown size={16} style={{ transform: showPaste ? 'rotate(180deg)' : 'none', transition: '.2s' }} />
          Or paste an existing report
        </div>
        <AnimatePresence>
          {showPaste && (
            <motion.div className="paste-section" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }}>
              <textarea
                value={pastedReport}
                onChange={e => setPastedReport(e.target.value)}
                placeholder="Paste a Markdown research report to skip the Genie step …"
                rows={6}
              />
            </motion.div>
          )}
        </AnimatePresence>

        {/* ── GENERATE BUTTON ────────── */}
        <div className="gen-section">
          <motion.button
            className="gen-btn"
            onClick={generate}
            disabled={!canGenerate || generating}
            whileHover={canGenerate && !generating ? { scale: 1.02 } : {}}
            whileTap={canGenerate && !generating ? { scale: 0.98 } : {}}
          >
            {generating ? <Loader2 size={20} className="spin" /> : <Sparkles size={20} />}
            {generating ? 'Generating …' : 'Generate Presentation'}
          </motion.button>
        </div>

        {/* ── PROGRESS TIMELINE ──────── */}
        <AnimatePresence>
          {(steps.length > 0 || genieSteps.length > 0) && generating && (
            <motion.div className="progress-panel" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <div className="progress-title">Processing Pipeline</div>
              <div className="timeline">
                {steps.map((s, i) => (
                  <motion.div key={s.id} className={`timeline-item ${s.status}`} initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.1 }}>
                    <div className="timeline-dot">
                      {s.status === 'done' ? <CheckCircle2 size={18} /> : <Loader2 size={18} className="spin" />}
                    </div>
                    <div className="timeline-label">{s.label}</div>
                  </motion.div>
                ))}
              </div>

              {genieSteps.length > 0 && (
                <div className="genie-steps">
                  <div className="genie-steps-title">
                    <Brain size={16} /> Genie Reasoning
                  </div>
                  <div className="genie-steps-list">
                    {genieSteps.map((gs, i) => {
                      const StepIcon = ICONS[gs.icon] || Loader2
                      return (
                        <motion.div key={i} className={`genie-step ${gs.status}`} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}>
                          <StepIcon size={14} className={gs.status === 'running' ? 'spin' : ''} />
                          <span className="gs-title">{gs.title}</span>
                          {gs.content && <span className="gs-content">{gs.content.slice(0, 100)}</span>}
                        </motion.div>
                      )
                    })}
                  </div>
                </div>
              )}
            </motion.div>
          )}
        </AnimatePresence>

        {/* ── ERROR ──────────────────── */}
        <AnimatePresence>
          {error && (
            <motion.div className="error-panel" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <AlertCircle size={18} />
              <span>{error}</span>
              <button onClick={() => setError(null)}><X size={16} /></button>
            </motion.div>
          )}
        </AnimatePresence>

        {/* ── RESULTS ────────────────── */}
        {result && (
          <motion.section ref={resultRef} className="results" initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }}>
            <div className="results-header">
              <div>
                <h2>{result.slides?.deck_title || 'Your Presentation'}</h2>
                <p className="results-sub">{slides.length} slides with speaker notes</p>
              </div>
              <div className="results-actions">
                <a href={`${API}/api/download/${result.file}`} className="dl-btn">
                  <Download size={18} />
                  Download .pptx
                </a>
              </div>
            </div>

            {/* Slide preview */}
            <div className="slide-viewer">
              <div className="slide-nav-bar">
                <button onClick={() => setCurrentSlide(Math.max(0, currentSlide - 1))} disabled={currentSlide === 0}>
                  <ChevronLeft size={20} />
                </button>
                <span className="slide-counter">
                  {currentSlide + 1} <span className="sep">/</span> {slides.length}
                </span>
                <button onClick={() => setCurrentSlide(Math.min(slides.length - 1, currentSlide + 1))} disabled={currentSlide === slides.length - 1}>
                  <ChevronRight size={20} />
                </button>
              </div>

              <AnimatePresence mode="wait">
                <motion.div key={currentSlide} className="slide-card" initial={{ opacity: 0, x: 40 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -40 }} transition={{ duration: 0.25 }}>
                  <SlidePreview slide={slides[currentSlide]} index={currentSlide} />
                  {slides[currentSlide]?.pitch && (
                    <div className="pitch-panel">
                      <div className="pitch-header">
                        <Mic size={14} />
                        <span>Speaker Notes</span>
                      </div>
                      <p className="pitch-text">{slides[currentSlide].pitch}</p>
                    </div>
                  )}
                </motion.div>
              </AnimatePresence>

              <div className="slide-dots">
                {slides.map((_, i) => (
                  <button key={i} className={`dot ${i === currentSlide ? 'active' : ''}`} onClick={() => setCurrentSlide(i)} />
                ))}
              </div>
            </div>

            {/* Thumbnail strip */}
            <div className="thumb-strip">
              {slides.map((s, i) => (
                <div key={i} className={`thumb ${i === currentSlide ? 'active' : ''}`} onClick={() => setCurrentSlide(i)}>
                  <div className={`thumb-inner ${['title','section_header','key_metrics','takeaway'].includes(s.layout) ? 'dark' : 'light'}`}>
                    <span className="thumb-num">{i + 1}</span>
                    <span className="thumb-title">{(s.title || '').slice(0, 30)}</span>
                  </div>
                </div>
              ))}
            </div>
          </motion.section>
        )}
      </div>

      <footer className="footer">
        Deep Research → Executive Deck &middot; Powered by Databricks Genie & Claude
      </footer>
    </div>
  )
}


/* ── SLIDE PREVIEW COMPONENT ─────────── */

function SlidePreview({ slide, index }) {
  if (!slide) return null
  const { layout } = slide
  const num = index + 1

  if (layout === 'title') {
    return (
      <div className="slide-render dark">
        <div className="sr-accent-bar full" />
        <div className="sr-title-content">
          <h2>{slide.title}</h2>
          <p className="sr-subtitle">{slide.subtitle}</p>
        </div>
      </div>
    )
  }

  if (layout === 'section_header') {
    return (
      <div className="slide-render dark center">
        <div className="sr-section-bar" />
        <h2>{slide.title}</h2>
        <span className="sr-num">{num}</span>
      </div>
    )
  }

  if (layout === 'key_metrics') {
    return (
      <div className="slide-render dark">
        <h3 className="sr-heading">{slide.title}</h3>
        <div className="sr-section-bar" />
        <div className="sr-metrics">
          {(slide.metrics || []).map((m, i) => (
            <div key={i} className="sr-metric-card">
              <div className="sr-metric-label">{m.label}</div>
              <div className="sr-metric-value">{m.value}</div>
              <div className="sr-metric-detail">{m.detail}</div>
            </div>
          ))}
        </div>
        <span className="sr-num">{num}</span>
      </div>
    )
  }

  if (layout === 'two_column') {
    return (
      <div className="slide-render light">
        <div className="sr-top-bar navy" />
        <h3 className="sr-heading dark-text">{slide.title}</h3>
        <div className="sr-columns">
          <div className="sr-col">
            <div className="sr-col-title">{slide.left_title}</div>
            {(slide.left_bullets || []).map((b, i) => <div key={i} className="sr-bullet">{b}</div>)}
          </div>
          <div className="sr-divider" />
          <div className="sr-col">
            <div className="sr-col-title">{slide.right_title}</div>
            {(slide.right_bullets || []).map((b, i) => <div key={i} className="sr-bullet">{b}</div>)}
          </div>
        </div>
        <span className="sr-num light-num">{num}</span>
      </div>
    )
  }

  if (layout === 'takeaway') {
    return (
      <div className="slide-render dark">
        <h3 className="sr-heading">{slide.title}</h3>
        <div className="sr-section-bar orange" />
        <p className="sr-highlight">{slide.message}</p>
        <div className="sr-supporting">
          {(slide.supporting_points || []).map((p, i) => <div key={i} className="sr-bullet light">{p}</div>)}
        </div>
        <span className="sr-num">{num}</span>
      </div>
    )
  }

  if (layout === 'bar_chart') {
    return <BarChartPreview slide={slide} num={num} />
  }

  if (layout === 'line_chart') {
    return <LineChartPreview slide={slide} num={num} />
  }

  if (layout === 'pie_chart') {
    return <PieChartPreview slide={slide} num={num} />
  }

  return (
    <div className="slide-render light">
      <div className="sr-left-bar" />
      <h3 className="sr-heading dark-text">{slide.title}</h3>
      <div className="sr-accent-line" />
      <div className="sr-bullets">
        {(slide.bullets || []).map((b, i) => <div key={i} className="sr-bullet">{b}</div>)}
      </div>
      <span className="sr-num light-num">{num}</span>
    </div>
  )
}


/* ── CHART PREVIEW COMPONENTS ────────── */

const CHART_PALETTE = ['#2D82B7','#E8792F','#10B981','#8B5CF6','#EF4444','#F59E0B','#06B6D4','#EC4899']

function ChartBullets({ bullets }) {
  if (!bullets || bullets.length === 0) return null
  return (
    <div className="chart-bullets">
      {bullets.map((b, i) => (
        <div key={i} className="chart-bullet-item">
          <span className="chart-bullet-dot" />
          <span>{b}</span>
        </div>
      ))}
    </div>
  )
}

function BarChartPreview({ slide, num }) {
  const cd = slide.chart_data || {}
  const cats = cd.categories || []
  const series = cd.series || []
  const allVals = series.flatMap(s => s.values || [])
  const maxVal = Math.max(...allVals, 1)
  const yLabel = cd.y_axis_label || ''

  return (
    <div className="slide-render light">
      <div className="sr-left-bar" />
      <h3 className="sr-heading dark-text">{slide.title}</h3>
      <div className="sr-accent-line" />
      {yLabel && <div className="chart-y-label">{yLabel}</div>}
      <div className="chart-container bar-chart">
        {series.length <= 1 ? (
          cats.map((cat, i) => {
            const val = series[0]?.values?.[i] ?? 0
            const pct = (val / maxVal) * 100
            return (
              <div key={i} className="bar-row">
                <span className="bar-label">{cat}</span>
                <div className="bar-track">
                  <motion.div className="bar-fill" style={{ background: CHART_PALETTE[i % CHART_PALETTE.length] }}
                    initial={{ width: 0 }} animate={{ width: `${pct}%` }} transition={{ duration: 0.6, delay: i * 0.05 }} />
                </div>
                <span className="bar-value">{typeof val === 'number' ? (val % 1 ? val.toFixed(1) : val) : val}</span>
              </div>
            )
          })
        ) : (
          cats.map((cat, ci) => (
            <div key={ci} className="bar-group">
              <span className="bar-label">{cat}</span>
              <div className="bar-group-bars">
                {series.map((s, si) => {
                  const val = s.values?.[ci] ?? 0
                  const pct = (val / maxVal) * 100
                  return (
                    <div key={si} className="bar-row-multi">
                      <div className="bar-track">
                        <motion.div className="bar-fill" style={{ background: CHART_PALETTE[si % CHART_PALETTE.length] }}
                          initial={{ width: 0 }} animate={{ width: `${pct}%` }} transition={{ duration: 0.6, delay: ci * 0.05 }} />
                      </div>
                      <span className="bar-value-sm">{typeof val === 'number' ? (val % 1 ? val.toFixed(1) : val) : val}</span>
                    </div>
                  )
                })}
              </div>
            </div>
          ))
        )}
        {series.length > 1 && (
          <div className="chart-legend">
            {series.map((s, i) => (
              <span key={i} className="legend-item">
                <span className="legend-dot" style={{ background: CHART_PALETTE[i % CHART_PALETTE.length] }} />
                {s.name}
              </span>
            ))}
          </div>
        )}
      </div>
      <ChartBullets bullets={slide.bullets} />
      <span className="sr-num light-num">{num}</span>
    </div>
  )
}

function LineChartPreview({ slide, num }) {
  const cd = slide.chart_data || {}
  const cats = cd.categories || []
  const series = cd.series || []
  const allVals = series.flatMap(s => s.values || [])
  const maxVal = Math.max(...allVals, 1)
  const minVal = Math.min(...allVals, 0)
  const range = maxVal - minVal || 1
  const yLabel = cd.y_axis_label || ''

  const W = 100, H = 60, LEFT_PAD = 12, PAD_TOP = 4, PAD_RIGHT = 4, PAD_BOTTOM = 8

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map(f => {
    const val = maxVal - f * range
    return { f, val, y: PAD_TOP + (H - PAD_TOP - PAD_BOTTOM) * f }
  })

  const fmtVal = v => {
    if (Math.abs(v) >= 1e9) return (v / 1e9).toFixed(1) + 'B'
    if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + 'M'
    if (Math.abs(v) >= 1e3) return (v / 1e3).toFixed(1) + 'K'
    return v % 1 ? v.toFixed(1) : String(v)
  }

  return (
    <div className="slide-render light">
      <div className="sr-left-bar" />
      <h3 className="sr-heading dark-text">{slide.title}</h3>
      <div className="sr-accent-line" />
      {yLabel && <div className="chart-y-label">{yLabel}</div>}
      <div className="chart-container line-chart">
        <svg viewBox={`0 0 ${W} ${H}`} className="line-svg">
          {yTicks.map((t, i) => (
            <g key={i}>
              <line x1={LEFT_PAD} y1={t.y} x2={W - PAD_RIGHT} y2={t.y} stroke="#E2E8F0" strokeWidth="0.3" />
              <text x={LEFT_PAD - 1} y={t.y + 1} textAnchor="end" fontSize="2.6" fill="#9CA3AF">{fmtVal(t.val)}</text>
            </g>
          ))}
          {series.map((s, si) => {
            const pts = (s.values || []).map((v, i) => {
              const x = LEFT_PAD + (i / Math.max(cats.length - 1, 1)) * (W - LEFT_PAD - PAD_RIGHT)
              const y = PAD_TOP + (1 - (v - minVal) / range) * (H - PAD_TOP - PAD_BOTTOM)
              return `${x},${y}`
            }).join(' ')
            return <polyline key={si} points={pts} fill="none" stroke={CHART_PALETTE[si % CHART_PALETTE.length]}
              strokeWidth="1.2" strokeLinejoin="round" strokeLinecap="round" />
          })}
          {series.map((s, si) =>
            (s.values || []).map((v, i) => {
              const x = LEFT_PAD + (i / Math.max(cats.length - 1, 1)) * (W - LEFT_PAD - PAD_RIGHT)
              const y = PAD_TOP + (1 - (v - minVal) / range) * (H - PAD_TOP - PAD_BOTTOM)
              return <circle key={`${si}-${i}`} cx={x} cy={y} r="1.2" fill={CHART_PALETTE[si % CHART_PALETTE.length]} />
            })
          )}
          {cats.map((c, i) => {
            const x = LEFT_PAD + (i / Math.max(cats.length - 1, 1)) * (W - LEFT_PAD - PAD_RIGHT)
            return <text key={i} x={x} y={H - PAD_BOTTOM + 5} textAnchor="middle" fontSize="2.8" fill="#6B7280">{c}</text>
          })}
        </svg>
        {series.length > 1 && (
          <div className="chart-legend">
            {series.map((s, i) => (
              <span key={i} className="legend-item">
                <span className="legend-dot" style={{ background: CHART_PALETTE[i % CHART_PALETTE.length] }} />
                {s.name}
              </span>
            ))}
          </div>
        )}
      </div>
      <ChartBullets bullets={slide.bullets} />
      <span className="sr-num light-num">{num}</span>
    </div>
  )
}

function PieChartPreview({ slide, num }) {
  const cd = slide.chart_data || {}
  const cats = cd.categories || []
  const vals = cd.values || []
  const total = vals.reduce((a, b) => a + b, 0) || 1

  const CX = 30, CY = 28, R = 22
  let cumAngle = -Math.PI / 2

  const slices = vals.map((v, i) => {
    const angle = (v / total) * 2 * Math.PI
    const startAngle = cumAngle
    cumAngle += angle
    const endAngle = cumAngle
    const largeArc = angle > Math.PI ? 1 : 0
    const x1 = CX + R * Math.cos(startAngle)
    const y1 = CY + R * Math.sin(startAngle)
    const x2 = CX + R * Math.cos(endAngle)
    const y2 = CY + R * Math.sin(endAngle)
    const d = `M${CX},${CY} L${x1},${y1} A${R},${R} 0 ${largeArc} 1 ${x2},${y2} Z`
    return { d, color: CHART_PALETTE[i % CHART_PALETTE.length], pct: ((v / total) * 100).toFixed(1) }
  })

  return (
    <div className="slide-render light">
      <div className="sr-left-bar" />
      <h3 className="sr-heading dark-text">{slide.title}</h3>
      <div className="sr-accent-line" />
      <div className="chart-container pie-chart">
        <svg viewBox="0 0 60 56" className="pie-svg">
          {slices.map((s, i) => (
            <path key={i} d={s.d} fill={s.color} stroke="#F4F6F9" strokeWidth="0.5" />
          ))}
        </svg>
        <div className="pie-legend">
          {cats.map((c, i) => (
            <div key={i} className="pie-legend-row">
              <span className="legend-dot" style={{ background: CHART_PALETTE[i % CHART_PALETTE.length] }} />
              <span className="pie-legend-label">{c}</span>
              <span className="pie-legend-pct">{slices[i]?.pct}%</span>
            </div>
          ))}
        </div>
      </div>
      <ChartBullets bullets={slide.bullets} />
      <span className="sr-num light-num">{num}</span>
    </div>
  )
}
