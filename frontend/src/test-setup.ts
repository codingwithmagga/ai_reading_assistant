import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";

// The first render of a test file can exceed the default second on a busy
// machine, which made findBy and waitFor fail at random.
configure({ asyncUtilTimeout: 5000 });

// jsdom does not implement page scrolling.
window.scrollTo = () => {};
window.scrollBy = () => {};
