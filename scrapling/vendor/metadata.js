(function webpackUniversalModuleDefinition(root, factory) {
	if(typeof exports === 'object' && typeof module === 'object')
		module.exports = factory();
	else if(typeof define === 'function' && define.amd)
		define([], factory);
	else {
		var a = factory();
		for(var i in a) (typeof exports === 'object' ? exports : root)[i] = a[i];
	}
})(this, () => {
return /******/ (() => { // webpackBootstrap
/******/ 	"use strict";
/******/ 	var __webpack_modules__ = ({

/***/ 658:
/***/ ((__unused_webpack_module, __webpack_exports__, __webpack_require__) => {

__webpack_require__.r(__webpack_exports__);
/* harmony export */ __webpack_require__.d(__webpack_exports__, {
/* harmony export */   getMetadata: () => (/* binding */ getMetadata)
/* harmony export */ });
/**
 * Includes code from https://github.com/mozilla/page-metadata-parser
 * Copyright 2014-2022 Mozilla / Mozilla Public License 2.0
 **/
const { metadataRuleSets } = __webpack_require__(914);

/**
 * @param {import("./types").MetadataRuleset} ruleSet
 * @returns {(doc: Document, context: import("./types").PageMetadataContext) => string | null}
 **/
function buildRuleSet(ruleSet) {
  return (doc, context) => {
    let maxScore = 0;
    let maxValue;

    for (let currRule = 0; currRule < ruleSet.rules.length; currRule++) {
      const [query, handler] = ruleSet.rules[currRule];

      /** @type {HTMLElement[]} */
      const elements = Array.from(doc.querySelectorAll(query));

      if (elements.length) {
        for (const element of elements) {
          let score = ruleSet.rules.length - currRule;

          if (ruleSet.scorers) {
            for (const scorer of ruleSet.scorers) {
              const newScore = scorer(element, score);

              if (newScore) {
                score = newScore;
              }
            }
          }

          if (score > maxScore) {
            maxScore = score;
            maxValue = handler(element);
          }
        }
      }
    }

    if (!maxValue && ruleSet.defaultValue) {
      maxValue = ruleSet.defaultValue(context);
    }

    if (maxValue) {
      if (ruleSet.processors) {
        for (const processor of ruleSet.processors) {
          maxValue = processor(maxValue, context);
        }
      }

      if (maxValue.trim) {
        maxValue = maxValue.trim();
      }

      return maxValue;
    }
  };
}

/**
 * @param {Document} doc
 * @param {string} url
 * @param {Record<keyof import("./types").PageMetadata, import("./types").MetadataRuleset>} customRuleSets
 * @returns {import("./types").PageMetadata}
 **/
function getMetadata(doc, url, customRuleSets) {
  /** @type {import("./types").PageMetadata} */
  // @ts-ignore
  const metadata = {};
  const context = {
    url,
  };

  const ruleSets = customRuleSets || metadataRuleSets;

  /** @type {(keyof import("./types").PageMetadata)[]} */
  // @ts-ignore
  const keys = Object.keys(ruleSets);
  keys.map((ruleSetKey) => {
    const ruleSet = ruleSets[ruleSetKey];
    const builtRuleSet = buildRuleSet(ruleSet);
    // @ts-ignore
    metadata[ruleSetKey] = builtRuleSet(doc, context);
  });

  return metadata;
}


/***/ }),

/***/ 914:
/***/ ((__unused_webpack_module, __webpack_exports__, __webpack_require__) => {

__webpack_require__.r(__webpack_exports__);
/* harmony export */ __webpack_require__.d(__webpack_exports__, {
/* harmony export */   metadataRuleSets: () => (/* binding */ metadataRuleSets)
/* harmony export */ });
/**
 * Includes code from https://github.com/mozilla/page-metadata-parser
 * Copyright 2014-2022 Mozilla / Mozilla Public License 2.0
 **/

/**
 * @param {string} base
 * @param {string} relative
 * @returns {string}
 **/
function makeUrlAbsolute(base, relative) {
  return new URL(relative, base).href;
}

/**
 * @param {string} url
 * @returns {string}
 **/
function parseUrl(url) {
  return new URL(url).host;
}

/**
 * @param {string} host
 * @returns {string}
 **/
function getProvider(host) {
  return host
    .replace(/www[a-zA-Z0-9]*\./, "")
    .replace(".co.", ".")
    .split(".")
    .slice(0, -1)
    .join(" ");
}

/**
 * @type {Record<keyof import("./types").PageMetadata, import("./types").MetadataRuleset>}
 **/
const metadataRuleSets = {
  description: {
    rules: [
      ['meta[property="og:description"]', (element) => element.getAttribute("content")],
      ['meta[name="description" i]', (element) => element.getAttribute("content")],
    ],
  },

  icon: {
    rules: [
      ['link[rel="apple-touch-icon"]', (element) => element.getAttribute("href")],
      ['link[rel="apple-touch-icon-precomposed"]', (element) => element.getAttribute("href")],
      ['link[rel="icon" i]', (element) => element.getAttribute("href")],
      ['link[rel="fluid-icon"]', (element) => element.getAttribute("href")],
      ['link[rel="shortcut icon"]', (element) => element.getAttribute("href")],
      ['link[rel="Shortcut Icon"]', (element) => element.getAttribute("href")],
      ['link[rel="mask-icon"]', (element) => element.getAttribute("href")],
    ],
    scorers: [
      // Handles the case where multiple icons are listed with specific sizes ie
      // <link rel="icon" href="small.png" sizes="16x16">
      // <link rel="icon" href="large.png" sizes="32x32">
      (element, score) => {
        const sizes = element.getAttribute("sizes");

        if (sizes) {
          const sizeMatches = sizes.match(/\d+/g);
          if (sizeMatches) {
            return sizeMatches[0];
          }
        }
      },
    ],
    defaultValue: (context) => "favicon.ico",
    processors: [(icon_url, context) => makeUrlAbsolute(context.url, icon_url)],
  },

  image: {
    rules: [
      ['meta[property="og:image:secure_url"]', (element) => element.getAttribute("content")],
      ['meta[property="og:image:url"]', (element) => element.getAttribute("content")],
      ['meta[property="og:image"]', (element) => element.getAttribute("content")],
      ['meta[name="twitter:image"]', (element) => element.getAttribute("content")],
      ['meta[property="twitter:image"]', (element) => element.getAttribute("content")],
      ['meta[name="thumbnail"]', (element) => element.getAttribute("content")],
    ],
    processors: [(image_url, context) => makeUrlAbsolute(context.url, image_url)],
  },

  keywords: {
    rules: [['meta[name="keywords" i]', (element) => element.getAttribute("content")]],
    processors: [(keywords, context) => keywords.split(",").map((/** @type {string} */ keyword) => keyword.trim())],
  },

  title: {
    rules: [
      ['meta[property="og:title"]', (element) => element.getAttribute("content")],
      ['meta[name="twitter:title"]', (element) => element.getAttribute("content")],
      ['meta[property="twitter:title"]', (element) => element.getAttribute("content")],
      ['meta[name="hdl"]', (element) => element.getAttribute("content")],
      ["title", (element) => element.textContent],
    ],
  },

  language: {
    rules: [
      ["html[lang]", (element) => element.getAttribute("lang")],
      ['meta[name="language" i]', (element) => element.getAttribute("content")],
    ],
    processors: [(language, context) => language.split("-")[0]],
  },

  type: {
    rules: [['meta[property="og:type"]', (element) => element.getAttribute("content")]],
  },

  url: {
    rules: [
      ["a.amp-canurl", (element) => element.getAttribute("href")],
      ['link[rel="canonical"]', (element) => element.getAttribute("href")],
      ['meta[property="og:url"]', (element) => element.getAttribute("content")],
    ],
    defaultValue: (context) => context.url,
    processors: [(url, context) => makeUrlAbsolute(context.url, url)],
  },

  provider: {
    rules: [['meta[property="og:site_name"]', (element) => element.getAttribute("content")]],
    defaultValue: (context) => getProvider(parseUrl(context.url)),
  },

  published: {
    rules: [
      ['meta[name="date-pub"]', (element) => element.getAttribute("content")],
      ['meta[property="article:published_time"]', (element) => element.getAttribute("content")],
      ['meta[name="datePublished"]', (element) => element.getAttribute("content")],
      ['meta[name="iso-8601-publish-date"]', (element) => element.getAttribute("content")],
      ['meta[name="cXenseParse:recs:publishtime"]', (element) => element.getAttribute("content")],
      ['meta[name="sailthru.date"]', (element) => element.getAttribute("content")],
    ],
  },

  locale: {
    rules: [['meta[property="og:locale"]', (element) => element.getAttribute("content")]],
  },
};


/***/ })

/******/ 	});
/************************************************************************/
/******/ 	// The module cache
/******/ 	var __webpack_module_cache__ = {};
/******/ 	
/******/ 	// The require function
/******/ 	function __webpack_require__(moduleId) {
/******/ 		// Check if module is in cache
/******/ 		var cachedModule = __webpack_module_cache__[moduleId];
/******/ 		if (cachedModule !== undefined) {
/******/ 			return cachedModule.exports;
/******/ 		}
/******/ 		// Create a new module (and put it into the cache)
/******/ 		var module = __webpack_module_cache__[moduleId] = {
/******/ 			// no module.id needed
/******/ 			// no module.loaded needed
/******/ 			exports: {}
/******/ 		};
/******/ 	
/******/ 		// Execute the module function
/******/ 		__webpack_modules__[moduleId](module, module.exports, __webpack_require__);
/******/ 	
/******/ 		// Return the exports of the module
/******/ 		return module.exports;
/******/ 	}
/******/ 	
/************************************************************************/
/******/ 	/* webpack/runtime/define property getters */
/******/ 	(() => {
/******/ 		// define getter functions for harmony exports
/******/ 		__webpack_require__.d = (exports, definition) => {
/******/ 			for(var key in definition) {
/******/ 				if(__webpack_require__.o(definition, key) && !__webpack_require__.o(exports, key)) {
/******/ 					Object.defineProperty(exports, key, { enumerable: true, get: definition[key] });
/******/ 				}
/******/ 			}
/******/ 		};
/******/ 	})();
/******/ 	
/******/ 	/* webpack/runtime/hasOwnProperty shorthand */
/******/ 	(() => {
/******/ 		__webpack_require__.o = (obj, prop) => (Object.prototype.hasOwnProperty.call(obj, prop))
/******/ 	})();
/******/ 	
/******/ 	/* webpack/runtime/make namespace object */
/******/ 	(() => {
/******/ 		// define __esModule on exports
/******/ 		__webpack_require__.r = (exports) => {
/******/ 			if(typeof Symbol !== 'undefined' && Symbol.toStringTag) {
/******/ 				Object.defineProperty(exports, Symbol.toStringTag, { value: 'Module' });
/******/ 			}
/******/ 			Object.defineProperty(exports, '__esModule', { value: true });
/******/ 		};
/******/ 	})();
/******/ 	
/************************************************************************/
var __webpack_exports__ = {};
__webpack_require__.r(__webpack_exports__);
/* harmony export */ __webpack_require__.d(__webpack_exports__, {
/* harmony export */   getPageMetadata: () => (/* binding */ getPageMetadata)
/* harmony export */ });
/* eslint-disable no-console */
const { getMetadata } = __webpack_require__(658);
const { metadataRuleSets } = __webpack_require__(914);

/**
 * Parse page metadata and also LD+JSON if present.
 *
 * @param {Document} document
 * @param {string} url
 * @returns {import("./types").PageMetadata}
 */
function getPageMetadata(document, url) {
  const metadata = getMetadata(document, url, metadataRuleSets);

  const ld = document.querySelector('script[type="application/ld+json"]');
  if (ld && ld.textContent) {
    try {
      const info = JSON.parse(ld.textContent);

      if (info["@graph"]) {
        // @ts-ignore
        info["@graph"].forEach((l) => {
          if (l.datePublished) {
            metadata.published = l.datePublished;
          }
        });
      }

      if (info.datePublished) {
        metadata.published = info.datePublished;
      }
    } catch (e) {
      console.warn("Failed to parse ld+json for", url, e);
    }
  }

  return metadata;
}

/******/ 	return __webpack_exports__;
/******/ })()
;
});