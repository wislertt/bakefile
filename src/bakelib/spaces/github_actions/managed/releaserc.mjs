const types = ["feat", "fix", "chore", "docs", "style", "refactor", "perf", "test", "build", "ci", "revert"]

const types_glob = `{${types.join(",")}}`

// the angular preset's own pattern has no "!", so a "feat(scope)!:" header would parse with no type and release nothing
// a "!" header lists under breaking changes
const parserOpts = {
    headerPattern: /^(\w*)(?:\((.*)\))?!?: (.*)$/,
    breakingHeaderPattern: /^(\w*)(?:\((.*)\))?!: (.*)$/,
    // Links only `#N`
    issuePrefixes: [/#(?=\d+(?![\w-]))/],
}

export default {
    branches: ["{{ bakefile.release_branch }}"],
    plugins: [
        [
            "@semantic-release/commit-analyzer",
            {
                preset: "angular",
                parserOpts,
                releaseRules: [
                    {
                        type: types_glob,
                        subject: "*\\[MAJOR\\]*",
                        release: "major",
                    },
                    {
                        type: types_glob,
                        subject: "*\\[MINOR\\]*",
                        release: "minor",
                    },
                    {
                        type: types_glob,
                        release: "patch",
                    },
                ],
            },
        ],
        ["@semantic-release/release-notes-generator", { preset: "angular", parserOpts }],
        "@semantic-release/github",
    ],
{% editable repo %}
{% endeditable %}
}
