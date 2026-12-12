// Contract outfitting. A job-specific instrument temporarily replaces the pilot's usual tool on that vehicle.
// Catalogue compatibility and ownership are checked both for previews and at deployment, including imported saves.
export function requiredTools(contract) {
  const ids = new Set(contract.equipment || []);
  for (const item of contract.deliverables || []) {
    if (item.required !== false && item.equipment) ids.add(item.equipment);
  }
  return [...ids];
}

// One instrument socket above the separate recovery basket. The renderer also checks this for direct callers.
export function fitsRail(items) {
  return items.filter(id => id !== 'gripper').length <= 1;
}

export function vehicleFit(save, data, contract, model) {
  const vehicle = save.vehicles[model];
  const allowed = !!vehicle && contract.vehicles.includes(model);
  const stock = data.items.filter(function fits(item) {
    return allowed && item.vehicles.includes(model) && save.owned.includes(item.id);
  });
  const tools = stock.filter(item => item.kind === 'equipment').map(item => item.id);
  const required = requiredTools(contract);
  const preferred = tools.includes(vehicle?.tool) ? vehicle.tool : '';
  const missing = required.filter(id => !tools.includes(id));
  const ready = allowed && fitsRail(required) && !missing.length;
  const selected = required.length ? required : preferred ? [preferred] : [];
  return { tools, required, mounted: ready ? selected : [], missing, ready };
}

// The equipment shop is closed to cosmetics in retail. Only standard safety/ID markings are available there.
export function markings(save, data, model, retail) {
  const options = ['none', 'hazard', 'number'];
  if (save.contracts.p0_induction?.completed) options.push('dive');
  if (!retail) {
    for (const item of data.items) {
      if (item.kind !== 'cosmetic' || !item.sticker || !item.vehicles.includes(model)) continue;
      if (save.owned.includes(item.id)) options.push(item.sticker);
    }
  }
  return options;
}

// Preserve the old global hangar preset until the first per-vehicle choice. Launch preferences remember the
// previous vehicle's decal globally, so it must not leak onto another hull with no choice of its own.
export function preferredMarking(save, model, options, hangarPreset) {
  const customised = Object.values(save.vehicles).some(entry => !!entry.marking);
  const selected = customised ? save.vehicles[model]?.marking : hangarPreset;
  return options.includes(selected) ? selected : 'none';
}

export function nextOption(options, current) {
  return options[(options.indexOf(current) + 1) % options.length];
}
