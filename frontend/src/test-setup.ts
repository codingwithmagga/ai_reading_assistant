import "@testing-library/jest-dom/vitest";

// jsdom does not implement page scrolling.
window.scrollTo = () => {};
