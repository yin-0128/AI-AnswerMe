/** Parts of a browser that jsdom does not have. */
window.matchMedia = (query: string) => ({ matches: false, media: query }) as MediaQueryList;
window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
// Current browsers return a promise from these, whatever the types say.
Element.prototype.scrollIntoView = () => Promise.resolve() as never;
Element.prototype.scrollTo = () => Promise.resolve() as never;
