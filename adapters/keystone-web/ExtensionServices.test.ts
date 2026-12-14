import { describe, expect, it } from "vitest"
import { parseRegistry } from "./ExtensionServices"
const service = { id: "update-manager", name: "Update Manager", status: "blocked", read_only: true }
const registry = (services: unknown[]) => ({ schema_version: 1, services })
describe("extension registry", () => {
  it("projects only public fields", () => {
    expect(parseRegistry(registry([{ ...service, secret: "hidden" }]))).toEqual([service])
  })
  it("accepts empty registry", () => expect(parseRegistry(registry([]))).toEqual([]))
  it("rejects duplicate ids", () => expect(() => parseRegistry(registry([service, service]))).toThrow())
  it("rejects unknown status", () => expect(() => parseRegistry(registry([{ ...service, status: "unknown" }]))).toThrow())
  it("rejects writable service", () => expect(() => parseRegistry(registry([{ ...service, read_only: false }]))).toThrow())
  it("rejects oversized registry", () => expect(() => parseRegistry(registry(Array(65).fill(service)))).toThrow())
})
