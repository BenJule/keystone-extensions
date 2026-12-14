import { useEffect, useState } from "react"

type Service = { id: string; name: string; status: string; read_only: true }
const states = new Set(["blocked", "evidence_ready", "healthy", "degraded", "unavailable"])

export function parseRegistry(value: unknown): Service[] {
  if (!value || typeof value !== "object") throw new Error("Invalid registry")
  const data = value as { schema_version?: unknown; services?: unknown }
  if (data.schema_version !== 1 || !Array.isArray(data.services) || data.services.length > 64)
    throw new Error("Unsupported registry")
  const seen = new Set<string>()
  return data.services.map((s: Service) => {
    if (!s || typeof s.id !== "string" || !/^[a-z][a-z0-9-]{0,63}$/.test(s.id) ||
        seen.has(s.id) || typeof s.name !== "string" || !s.name.trim() ||
        s.name.length > 100 || !states.has(s.status) || s.read_only !== true)
      throw new Error("Invalid service")
    seen.add(s.id)
    return { id: s.id, name: s.name, status: s.status, read_only: true }
  })
}

export function ExtensionServices() {
  const [services, setServices] = useState<Service[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 5000)
    fetch("/api/extensions/services", {
      credentials: "same-origin", cache: "no-store", signal: controller.signal,
    }).then(async response => {
      if (!response.ok) throw new Error("Registry unavailable")
      return parseRegistry(await response.json())
    }).then(value => { if (active) setServices(value) })
      .catch(() => { if (active) setFailed(true) })
      .finally(() => clearTimeout(timer))
    return () => { active = false; clearTimeout(timer); controller.abort() }
  }, [])
  return (
    <section className="space-y-3" aria-label="Keystone Extensions">
      <h2 className="text-sm font-medium">Keystone Extensions</h2>
      {failed ? <p role="status">Extension registry unavailable</p> :
        services === null ? <p role="status">Loading extensions…</p> :
        services.length === 0 ? <p role="status">No extensions registered</p> :
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {services.map(service => (
            <article key={service.id} className="rounded-lg border bg-card p-4">
              <h3 className="font-medium">{service.name}</h3>
              <p className="text-sm text-muted-foreground">{service.status}</p>
              <p className="text-xs text-muted-foreground">Read-only</p>
            </article>
          ))}
        </div>}
    </section>
  )
}
