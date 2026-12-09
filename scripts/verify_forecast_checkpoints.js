// Run in a fresh Explorer page with playwright-cli eval (see FORECAST_QUALITY.md).
() => {
  let checkpoints = 0;
  let comparisons = 0;
  let memberships = 0;
  let reviewBoundaries = 0;

  function check(ok, location, metric) {
    if (!ok) throw new Error(location + " differs on " + metric);
  }

  for (const claim of CLAIMS) {
    const posts = new Map(claim.tweets.map(post => [post.tweet_id, post]));
    check(posts.size === claim.tweets.length, claim.id, "unique post IDs");
    const reviewed = new Set(claim.checkpoints.flatMap(point => point.contributing_ids));
    for (const id of reviewed) {
      const post = posts.get(id);
      if (!post?.forecast_review?.side) continue;
      const boundary = Date.parse(post.created_at) + 3600000;
      const direct = { ...PARAMS, evidenceMode: "direct", echoMode: "noecho" };
      const contributes = (at, params) => aggregateJS(claim.tweets, at, params).usedIds.has(id);
      const location = claim.id + " / " + id;
      check(!contributes(boundary - 1, direct), location, "admission before embargo");
      check(contributes(boundary, direct), location, "admission at embargo");
      if (post.context_tier === 2) {
        check(!contributes(boundary, { ...direct, tierMode: "tier1" }), location, "full-context filter");
      }
      reviewBoundaries++;
    }
    for (const point of claim.checkpoints) {
      checkpoints++;
      const time = Date.parse(point.t);
      for (const [policy, echo] of [["direct", "noecho"], ["direct", "all"], ["broad", "noecho"]]) {
        const location = [claim.id, point.label, policy, echo].join(" / ");
        const settings = { ...PARAMS, evidenceMode: policy, echoMode: echo };
        const actual = aggregateJS(claim.tweets, time, settings);
        const prefix = policy === "direct" ? "" : "broader_";
        const stored = point[prefix + "p_tw_" + echo];
        check(Number.isFinite(actual.p) && Math.abs(actual.p - stored) <= 0.00005001, location, "probability");
        comparisons++;
        if (echo === "all") continue;
        const expected = point[prefix + "contributing_ids"];
        check(Array.isArray(expected), location, "recorded contributor IDs");
        const ids = [...actual.usedIds].sort();
        check(JSON.stringify(ids) === JSON.stringify([...expected].sort()), location, "contributor IDs");
        check(ids.length === point[prefix + "n_tweets"], location, "post count");
        check(actual.nAuthors === point[prefix + "n_authors"], location, "author count");
        check(ids.every(id => Date.parse(posts.get(id).created_at) <= time - 3600000), location, "publication embargo");
        memberships++;
      }
    }
  }
  return { claims: CLAIMS.length, checkpoints, probabilityComparisons: comparisons, membershipComparisons: memberships, reviewedEmbargoBoundaries: reviewBoundaries };
}
