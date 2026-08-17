# Sleeper MCP Server

A Model Context Protocol (MCP) server that provides Claude Desktop with access to Sleeper Fantasy Football API data. This server enables users to query league information, player data, matchups, and draft results through natural language interactions with Claude.

## Features

- **League Management**: Query leagues, rosters, users, and league settings
- **Draft Analysis**: Complete draft results with pick positions, keeper status, and team attribution
  - Full draft history with all rounds and picks
  - Player draft metadata showing original draft position and team
  - Keeper identification with 🔒 indicators
  - Free agent tracking for undrafted players
- **Player Information**: Search players, get statistics, and trending data
- **Matchup Analysis**: View current and historical matchups with real-time scoring
- **Projections and Draft Board**: Weekly and season projections scored in your league's own
  settings, with ADP and value over replacement
- **League Scouting**: Positional strength, depth, bye exposure and injury exposure across
  every roster, plus complementary trade fits
- **Start/Sit Optimization**: Optimal lineup for your actual roster slots, with the reasoning
  and the displaced starter shown
- **Intelligent Caching**: Optimized API usage with TTL-based caching
- **Rate Limiting**: Respects Sleeper API limits with exponential backoff

## Installation

### Prerequisites

- Python 3.10 or higher
- Claude Desktop application

### Install from Source

1. Clone the repository:
```bash
git clone <repository-url>
cd sleeper-mcp-server
```

2. Install the package:
```bash
pip install -e .
```

3. For development with testing and linting tools:
```bash
pip install -e ".[dev]"
```



## Configuration

### Claude Desktop MCP Configuration

Add the following configuration to your Claude Desktop MCP settings file:

**Location of config file:**
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`

**Basic Configuration:**
```json
{
  "mcpServers": {
    "sleeper": {
      "command": "python",
      "args": ["-m", "sleeper_mcp_server"],
      "disabled": false,
      "autoApprove": [
        "get_user_leagues",
        "get_league_info",
        "search_players",
        "get_trending_players",
        "get_nfl_state"
      ]
    }
  }
}
```

**Auto-approving every tool:**
```json
{
  "mcpServers": {
    "sleeper": {
      "command": "python",
      "args": ["-m", "sleeper_mcp_server"],
      "disabled": false,
      "autoApprove": [
        "get_user_leagues",
        "get_league_info",
        "get_league_rosters",
        "get_league_rosters_with_draft_info",
        "get_league_users",
        "get_roster_user_mapping",
        "get_league_draft",
        "search_players",
        "get_trending_players",
        "get_player_stats",
        "get_matchups",
        "get_matchup_scores",
        "get_nfl_state",
        "get_player_projections",
        "get_draft_board",
        "scout_league",
        "optimize_lineup"
      ]
    }
  }
}
```

## Available MCP Tools

### League Tools

#### `get_user_leagues`
Get all leagues for a username in a specific season.

**Parameters:**
- `username` (required): Sleeper username to look up
- `season` (optional): Season year (defaults to current season)

**Example Usage:**
```
Show me all leagues for username "john_doe"
Show me all leagues for username "john_doe" in 2025
```

#### `get_league_info`
Get detailed information about a specific league.

**Parameters:**
- `league_id` (required): League ID to retrieve information for

**Example Usage:**
```
Get information for league ID "123456789"
```

#### `get_league_rosters`
Get all team rosters in a league.

**Parameters:**
- `league_id` (required): League ID to retrieve rosters for

**Example Usage:**
```
Show me all rosters in league "123456789"
```

#### `get_league_users`
Get all users/participants in a league.

**Parameters:**
- `league_id` (required): League ID to retrieve users for

**Example Usage:**
```
Who are the users in league "123456789"?
```

#### `get_league_rosters_with_draft_info`
Get all team rosters in a league with complete draft position metadata for each player.

**Parameters:**
- `league_id` (required): League ID to retrieve rosters for

**Example Usage:**
```
Show me all rosters with draft information for league "123456789"
```

#### `get_roster_user_mapping`
Get a clear mapping of roster IDs to user names for a league.

**Parameters:**
- `league_id` (required): League ID to get roster-user mapping for

**Example Usage:**
```
Show me the roster to user mapping for league "123456789"
```

#### `get_league_draft`
Get complete draft results and pick information for a league.

**Parameters:**
- `league_id` (required): League ID to get draft information for

**Example Usage:**
```
Show me the draft results for league "123456789"
```

### Player Tools

#### `search_players`
Search for players by name with optional position filtering.

**Parameters:**
- `query` (required): Player name or partial name to search for
- `position` (optional): Position filter (QB, RB, WR, TE, K, DEF)

**Example Usage:**
```
Search for players named "Josh Allen"
Find all quarterbacks with "Josh" in their name
```

#### `get_trending_players`
Get trending players (most added/dropped).

**Parameters:**
- `sport` (optional): Sport type (default: "nfl")
- `add_drop` (optional): Type of trend - "add" or "drop" (default: "add")

**Example Usage:**
```
Show me the most added players this week
What players are being dropped the most?
```

#### `get_player_stats`
Get player statistics for a specific season and optional week.

**Parameters:**
- `player_id` (required): Player ID to get stats for
- `season` (optional): Season year (defaults to current season)
- `week` (optional): Week number within the season

**Example Usage:**
```
Get stats for player ID "4046"
Get stats for player ID "4046" in week 5
```

### Matchup Tools

#### `get_matchups`
Get matchups for a specific week in a league.

**Parameters:**
- `league_id` (required): League ID to retrieve matchups for
- `week` (required): Week number (1-22)

**Example Usage:**
```
Show me week 5 matchups for league "123456789"
```

#### `get_matchup_scores`
Get real-time scoring information for matchups in a specific week.

**Parameters:**
- `league_id` (required): League ID to retrieve scores for
- `week` (required): Week number (1-22)

**Example Usage:**
```
What are the current scores for week 8 in league "123456789"?
```

### State Tools

#### `get_nfl_state`
Get the current NFL state including season, week, and season type.

**Parameters:**
- None

**Example Usage:**
```
What's the current NFL week?
What season are we in?
```

### Projection Tools

Projections come from Sleeper's Rotowire consensus feed. One request covers every
NFL player for a week, so these are cheap to call repeatedly.

When you pass a `league_id`, projections are scored using **that league's own
`scoring_settings`** rather than an assumed format. This matters: a half-PPR league
reading a full-PPR board is being told the wrong thing about every pass catcher.

#### `get_player_projections`
Weekly projections, ranked, with an injury status, opponent, and a `why` breakdown of
the largest scoring contributions.

**Parameters:**
- `season` (optional): defaults to the current season
- `week` (optional): defaults to the current week
- `league_id` (optional): score in this league's settings instead of default PPR
- `positions` (optional): filter, e.g. `["RB", "WR"]`
- `limit` (optional): default 50

**Example Usage:**
```
Who are the top projected RBs this week in league 123456789?
Show me week 5 projections for my league
```

#### `get_draft_board`
Season-long projections joined to ADP, ranked by **value over replacement**.

Raw projected points are not comparable across positions — quarterbacks outscore
everyone in absolute terms while being one-per-team — so with a `league_id` this ranks
by `projected_points - replacement_points`, where replacement is the worst player at
that position still starting somewhere in the league. Both operands are in the output.

Positions default to what the league actually starts, read from `roster_positions`, so
a league with no kicker slot never sees kickers. The ADP column follows the league's
reception value (`adp_ppr` / `adp_half_ppr` / `adp_std`).

`value_vs_adp` is a stated rank subtraction: `adp_rank - projection_rank`. Positive
means the projections rank a player higher than the draft room does.

**Parameters:**
- `season` (optional), `league_id` (optional), `positions` (optional), `limit` (default 100)

**Example Usage:**
```
Build me a draft board for league 123456789
Who's going later than they should in my league?
```

### Analysis Tools

#### `scout_league`
Scout every roster in a league at once.

Returns, per team: positional strength and depth in the league's own scoring, rank and
gap to the league median within this league, bye exposure by future week (starters
only), and injury exposure with starters listed first. Players with no projection are
listed in `unscored_players` rather than silently treated as zero.

With `focus_team_id`, adds `trade_fits` — a complementary-need match stating one team's
measured surplus against another's measured need, with the ranks that justify the
claim. It reports evidence, not a trade value; see `docs/adr/0003`.

**Parameters:**
- `league_id` (required)
- `season`, `week` (optional): default to current
- `platform` (optional): `"sleeper"` or `"espn"`
- `focus_team_id` (optional): your roster ID, to get trade fits

**Example Usage:**
```
Scout league 123456789 and tell me who's weakest at TE
Who should I trade with? My roster is 4
```

#### `optimize_lineup`
Recommend a starting lineup for one team, scored in the league's own settings.

Each recommended change carries its projected points, the starter it displaces, and a
`why` breakdown. Two behaviours are deliberate:

- A player with **no projection is never auto-started** — they are excluded and reported
  in `flags`. A silent zero produces a confidently wrong benching.
- **Bye weeks come from the NFL schedule**, not from a missing projection row. Absence
  and bye are different failure modes.

**Parameters:**
- `league_id`, `team_id` (required)
- `season`, `week` (optional): default to current
- `platform` (optional): `"sleeper"` or `"espn"`
- `include_questionable` (optional, default `true`)

**Example Usage:**
```
Optimize my lineup in league 123456789, I'm roster 4
Who should I start this week? Exclude questionable players
```

## Multi-platform support

The analysis tools take a `platform` parameter. Sleeper works with no credentials.
ESPN is not yet implemented; calling it returns an actionable error rather than
failing, and Sleeper is unaffected. See `docs/adr/0001-platform-adapter-seam.md` and
`docs/adr/0002-espn-via-thin-async-client.md`.

## API Rate Limiting and Caching

### Rate Limiting

The server implements intelligent rate limiting to respect Sleeper API guidelines:

- **Rate Limit**: Follows Sleeper's documented rate limits
- **Retry Logic**: Exponential backoff (1s, 2s, 4s, 8s) for rate-limited requests
- **Queue Management**: Requests are queued during rate limit periods
- **User Feedback**: Clear messages when rate limits are encountered

### Caching Strategy

Different data types have optimized cache TTL values:

| Data Type | Cache TTL | Reason |
|-----------|-----------|---------|
| Player Data | 1 hour | Relatively static during season |
| League Settings | 24 hours | Rarely change mid-season |
| Draft Data | 24 hours | Historical data, doesn't change |
| Matchup Data (active) | 5 minutes | Real-time scoring updates |
| Matchup Data (completed) | 1 hour | Historical data is stable |
| Trending Players | 30 minutes | Updated frequently |
| Roster Data | 15 minutes | Changes with transactions |
| Roster Data (with draft) | 15 minutes | Changes with transactions |

**Cache Features:**
- In-memory caching for optimal performance
- TTL-based expiration
- Automatic cache invalidation
- Cache hit/miss logging for monitoring

## Usage Examples

### Basic League Queries

```
# Get your leagues
"Show me all leagues for username 'myusername'"

# Get league details
"What are the settings for league ID '123456789'?"

# View rosters
"Show me all the rosters in my main league"

# View rosters with draft information
"Show me all rosters with draft info - I want to see where each player was drafted and by whom"
```

### Player Research

```
# Search for players
"Find all players named 'Cooper'"

# Get trending players
"What players are being added the most this week?"

# Player statistics
"Show me Josh Allen's stats"
"Show me Josh Allen's stats for week 5"
```

### Matchup Analysis

```
# Current week matchups
"What are this week's matchups in my league?"

# Live scoring
"What are the current scores for week 8?"

# Historical data
"Show me the results from week 3"
```

### Draft Analysis

```
# Complete draft results
"Show me the draft results for my league"

# Roster with draft info
"Show me all rosters with draft information - I want to see where each player was drafted"

# Keeper analysis
"Which players were kept from last year and what was their original draft cost?"

# Draft value analysis
"Show me players who are outperforming their draft position"
```

## Troubleshooting

### Common Issues

#### 1. Server Won't Start

**Symptoms:**
- Claude Desktop shows "Server unavailable" error
- No response from MCP tools

**Solutions:**
- Verify Python installation: `python --version` (should be 3.10+)
- Check package installation: `pip show sleeper-mcp-server`
- Verify Claude Desktop configuration syntax
- Check logs for specific error messages

#### 2. Authentication/API Errors

**Symptoms:**
- "API request failed" errors
- "Invalid league ID" messages

**Solutions:**
- Verify league IDs are correct (18-character strings)
- Check username spelling and case sensitivity
- Ensure Sleeper API is accessible from your network
- Try again after a few minutes (may be temporary API issues)

#### 3. Rate Limiting Issues

**Symptoms:**
- "Rate limit exceeded" messages
- Slow response times
- "Please wait" messages

**Solutions:**
- Wait for the specified retry period
- Reduce frequency of requests
- Use cached data when possible
- Check if multiple instances are running

#### 4. Cache Issues

**Symptoms:**
- Stale data being returned
- Inconsistent results

**Solutions:**
- Restart the MCP server to clear cache
- Adjust the TTL constants in `sleeper_mcp_server/cache.py`
- Check system memory availability

#### 5. Configuration Problems

**Symptoms:**
- Tools not appearing in Claude Desktop

**Solutions:**
- Validate JSON syntax in Claude Desktop config
- Restart Claude Desktop after configuration changes
- Check file permissions on config file

### Logging

The server logs to stderr at `INFO`. The level is set in `sleeper_mcp_server/__main__.py`;
there is no environment-variable override.

### Getting Help

1. **Check Logs**: Read the server's stderr output for detailed error information
2. **Verify Configuration**: Ensure Claude Desktop MCP configuration is correct
3. **Test API Access**: Verify you can access Sleeper API directly
4. **Update Dependencies**: Ensure all packages are up to date
5. **Restart Services**: Try restarting both the MCP server and Claude Desktop

### Performance Optimization

#### For Large Leagues
- Use position filtering in player searches
- Cache frequently accessed league data
- Limit historical matchup queries

#### For Multiple Leagues
- Batch similar requests when possible
- Use appropriate cache TTL settings
- Monitor rate limit usage

## Development

### Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=sleeper_mcp_server

# Run specific test file
pytest tests/test_server.py
```

### Code Quality

```bash
# Format code
black sleeper_mcp_server/

# Sort imports
isort sleeper_mcp_server/

# Lint code
flake8 sleeper_mcp_server/

# Type checking
mypy sleeper_mcp_server/
```

### Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests for new functionality
5. Ensure all tests pass
6. Submit a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Acknowledgments

- [Sleeper API](https://docs.sleeper.app/) for providing comprehensive fantasy football data including detailed draft information
- [Model Context Protocol](https://modelcontextprotocol.io/) for the MCP framework
- [Claude Desktop](https://claude.ai/desktop) for MCP integration

## Support

For issues and questions:
1. Check the troubleshooting section above
2. Review existing GitHub issues
3. Create a new issue with detailed information about your problem

---

**Note**: This MCP server is not officially affiliated with Sleeper. It's a third-party integration that uses Sleeper's public API.