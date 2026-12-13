# 0009 · Color-only frontend update

## Context

The migration includes the supplied light and dark palette. React workflows and layout are acceptance criteria.

## Decision

Apply palette roles to existing styles, status colors, illustrations and theme metadata. Keep the same fourteen class color IDs and names because they are saved in PostgreSQL. Use palette-derived shades for choices outside the provided colors.

## Tradeoffs and verification

Saved class IDs now display the corresponding shades in the new palette. Preserve theme switching, measure layout before and after, and compare both themes at desktop and mobile sizes.
