// managed by bakefile; run "bake mc blocks" to see what you may edit
export default {
    semi: false,
    tabWidth: 4,
    trailingComma: "es5",
    printWidth: 105,
    ignorePatterns: [
        // (editable) ignore patterns
        // managed-content template sources: bake renders them, so oxfmt must not reformat them
        "**/managed/",
    ],
    // (editable) more options
}
