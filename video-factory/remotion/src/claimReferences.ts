// Reference metadata only: this does not certify a source or a paraphrase.
export type ClaimCatalogEntry = { claim_id: string; text: string };
export type ContentKind = "factual" | "explanatory" | "illustrative" | "unknown";

const validId = (value: unknown): value is string =>
  typeof value === "string" && value.length === 30 && /^claim_[0-9a-f]{24}$/.test(value);

export const validateClaimReferences = (
  sections: unknown,
  catalog: unknown = [],
  schemaVersion?: unknown,
): void => {
  if (!Array.isArray(sections) || !Array.isArray(catalog) || catalog.length > 24) {
    throw new Error("Invalid claim reference data");
  }
  if (schemaVersion !== undefined && schemaVersion !== 1) {
    throw new Error("Unsupported claim schema");
  }
  const known = new Set<string>();
  for (const claim of catalog) {
    if (!claim || !validId(claim.claim_id) || known.has(claim.claim_id) ||
        typeof claim.text !== "string" || !claim.text.trim() || Array.from(claim.text.trim()).length > 600) {
      throw new Error("Invalid claim catalog entry");
    }
    known.add(claim.claim_id);
  }
  const tracked = schemaVersion === 1 || catalog.length > 0 || sections.some((s) => s?.claim_ids !== undefined);
  if (tracked && sections.length === 0) throw new Error("Tracked composition has no sections");
  const sectionIds = new Set<string>();
  for (const section of sections) {
    if (!section || typeof section !== "object") {
      if (tracked) throw new Error("Invalid tracked section");
      continue;
    }
    if (section.content_kind !== undefined && !["factual", "explanatory", "illustrative", "unknown"].includes(section.content_kind)) {
      throw new Error("Invalid content_kind");
    }
    if (tracked) {
      if (typeof section.text !== "string" || !section.text.trim()) throw new Error("Invalid tracked narration");
      if (typeof section.id !== "string" || !section.id.trim() || section.id.length > 120 || sectionIds.has(section.id)) {
        throw new Error("Invalid tracked section identity");
      }
      sectionIds.add(section.id);
      if (!Array.isArray(section.claim_ids)) throw new Error("Missing explicit claim_ids");
    }
    const references = section.claim_ids === undefined ? [] : section.claim_ids;
    if (!Array.isArray(references) || references.length > 24) throw new Error("Invalid claim_ids");
    const seen = new Set<string>();
    for (const reference of references) {
      if (!validId(reference) || !known.has(reference) || seen.has(reference)) {
        throw new Error("Dangling, invalid or duplicate claim reference");
      }
      seen.add(reference);
    }
    if (typeof section.text === "string" && /(?:claim|src)_[0-9a-f]{24}/.test(section.text)) {
      throw new Error("Claim references must not be narrated");
    }
  }
};
