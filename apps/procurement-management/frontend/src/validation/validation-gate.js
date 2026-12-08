/** The same gate is used by DOM submit events and direct save-method calls. */
export function createValidationGate() {
  let controller;
  return {
    attach(value) { controller = value; },
    detach(value) { if (controller === value) controller = undefined; },
    validate(options) { return controller?.validate(options) ?? true; },
    reset() { controller?.reset(); },
  };
}
