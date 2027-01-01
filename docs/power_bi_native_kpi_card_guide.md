# Building the "Sales by Project" KPI Banner in Power BI Desktop (Native Approach)

![Target KPI Card Design](/home/mahlon/.gemini/antigravity/brain/3c204bfb-18b5-4a6d-9c59-a23dd30490d9/.user_uploaded/media_1794147519894_4533e878.png)

This guide walks through building the **Sales by project, \$** translucent KPI banner using **100% native Power BI Desktop visuals and shapes**—no custom visuals or external tools required.

---

## Architecture Overview

To achieve the architectural photo background, frosted-glass banner, and side-by-side metric layout natively in Power BI Desktop, the design is constructed in layers from back to front:

```mermaid
flowchart TD
    CANVAS["1. Report Canvas Background (Building Photo + Soft Wash/Transparency)"] --> G["2. Grouped KPI Banner Component"]
    G --> H["Header Text Box ('Sales by project, $')"]
    G --> BG["Rounded Rectangle Shape (White Fill, 15-20% Transparency)"]
    G --> P1["Project 1 ('VERSAILLES')"]
    G --> P2["Project 2 ('EMINENT')"]
    G --> P3["Project 3 ('DREAM HOUSE')"]
    G --> P4["Project 4 ('FLIGHT')"]

    P1 --> C1["Card (new): Project Label + Sales ('57M')"]
    P1 --> V1["Card: Variance % ('+9%') with Conditional Color"]
```

---

## Step 1: Add the Architectural Background Image

In the reference image, an exterior building photograph sits behind the entire dashboard with a soft, faded wash on the left side so dark text (`Sales by project, $`) remains legible, while the building details show through the translucent white KPI card container.

There are two ways to set this up natively in Power BI Desktop:

### Option 1A: Full-Page Canvas Background (Recommended)
Use this when the building photo is the background for the entire report page:

1. Click on an empty area of the report canvas so no visuals are selected.
2. Open the **Format page** pane (paintbrush icon in the Visualizations pane).
3. Expand **Canvas background**:
   - **Color**: Set to light warm gray or off-white (`#F4F3F1` or `#FFFFFF`). This acts as the base color that blends with your image when you increase transparency.
   - **Image**: Click **Browse** and select your building/real estate image file (`.png`, `.jpg`, or `.svg`).
   - **Image fit**: Select **Fill** (crops to fill the 16:9 canvas without distorting proportions) or **Fit**.
   - **Transparency**: Set to **`25%–40%`** if using a raw photo, or **`0%`** if your image already has a white gradient fade applied on the left side.
4. *(Optional)* To recreate the exact **left-to-right fade** seen in the screenshot (where the left side of the canvas is light beige/white and the building appears on the right) without editing the photo outside Power BI:
   - Set **Canvas background** → **Transparency** to `15%`.
   - Go to **Insert** → **Shapes** → **Rectangle**, cover the left portion of the canvas, and in **Format shape** → **Style** → **Fill**, set the color to `#F5F4F2` with `20%` transparency (or place the image itself on the right half of the canvas using **Option 1B** below).

### Option 1B: Positioned Image Object on the Canvas
Use this if the building photo only occupies a specific region of the report (e.g., the right side of the page):

1. Go to the top ribbon and click **Insert** → **Image**, then select your building photograph.
2. Position and resize the image over the right half of your report area.
3. In the **Format image** pane:
   - **Style** → **Scaling**: Select **Fill** or **Normal**.
   - **General** → **Effects** → **Background**: Toggle **Off**.
4. Open **View** → **Selection** and drag this **Image** to the very bottom of the layer list so all shapes and cards sit on top of it.

> [!IMPORTANT]
> For the background image to show through the KPI card banner, **two things must be true**:
> 1. The **Rounded Rectangle container** must have its Fill Transparency set between **`15%` and `25%`**.
> 2. All **Card visuals** and **Text boxes** placed on top of the rectangle must have their **Background toggled Off**.

---

## Step 2: Create the Required DAX Measures

Before placing visuals on the canvas, create the measures that calculate sales, period-over-period variance, and dynamic text colors.

### 2.1 Base Sales Measure
1. Right-click your measures table in the **Data** pane and select **New measure**.
2. Enter the formula for total sales:
   ```dax
   Sales = SUM('Sales'[Amount])
   ```

### 2.2 Period Variance % Measure
1. Create a second measure for the percentage change (e.g., Year-over-Year or vs. Target):
   ```dax
   Sales Variance % = 
   VAR CurrentSales = [Sales]
   VAR PriorSales = CALCULATE([Sales], SAMEPERIODLASTYEAR('Date'[Date]))
   RETURN
       DIVIDE(CurrentSales - PriorSales, PriorSales)
   ```
2. With `Sales Variance %` selected in the **Data** pane, go to the **Measure tools** ribbon at the top.
3. In the **Format** dropdown box, type the following custom format string and press **Enter**:
   ```text
   +0%;-0%;0%
   ```
   > [!TIP]
   > Using `+0%;-0%;0%` forces Power BI to automatically prepend a `+` sign to positive numbers (`+9%`, `+29%`, `+11%`) and a `-` sign to negative numbers (`-4%`), matching the reference design.

### 2.3 Dynamic Color Measure (Green / Red)
1. Create a third measure to drive conditional formatting for the variance text:
   ```dax
   Variance Color = 
   IF(
       [Sales Variance %] >= 0, 
       "#10893E",  -- Green for positive/neutral
       "#D64550"   -- Muted red for negative
   )
   ```

---

## Step 3: Build the Translucent Container & Section Title

### 3.1 Set Up the Frosted Background Shape
1. On the top ribbon, go to **Insert** → **Shapes** → **Rounded Rectangle**.
2. Position and resize the shape on your canvas (for example: **Width** `880 px`, **Height** `115 px`).
3. With the shape selected, open the **Format** pane:
   - **Shape** → **Rounded corners**: Set to `8 px` (or `8%`).
   - **Style** → **Fill**:
     - **Color**: White (`#FFFFFF`)
     - **Transparency**: `15%` (adjust between `10%` and `20%` depending on the contrast of your canvas background image).
   - **Style** → **Border**: Toggle **Off**.
   - **Style** → **Shadow**: Toggle **Off**.

### 3.2 Add the Section Header (`Sales by project, \$`)
1. Go to **Insert** → **Text box**.
2. Type: `Sales by project, $`
3. Highlight the text and set:
   - **Font**: `Segoe UI`
   - **Size**: `14 pt`
   - **Color**: Dark Gray (`#252423`)
4. In the **Format text box** pane → **Effects**:
   - **Background**: Toggle **Off**.
5. Position the text box directly above the top-left edge of the rounded rectangle.

---

## Step 4: Build the First Project Block (`VERSAILLES`)

To get the exact inline layout where `57M` and `+9%` sit side-by-side on the same baseline (or stacked cleanly), configure the first project completely before duplicating it for the other three.

### Option A: Exact Side-by-Side Inline Layout (`57M  +9%`)

This layout uses a primary **Card (new)** visual for the project title and dollar value (`57M`), paired with a compact **Card** visual right next to it for the percentage (`+9%`).

#### 1. Create the Primary Card (`VERSAILLES` + `57M`)
1. From the **Visualizations** pane, click **Card (new)**.
2. Drag `[Sales]` into the **Data** field well.
3. Open the **Filters** pane → under **Filters on this visual**, drag your `Project Name` column in, select **Basic filtering**, and check **`VERSAILLES`**.
4. In the **Format visual** pane, apply these exact settings:

| Category | Section | Property | Setting |
| :--- | :--- | :--- | :--- |
| **Visual** | **Shape** | Shape | `Rectangle` |
| **Visual** | **Callout value** | Font | `Segoe UI`, `24 pt`, Regular/Semibold |
| **Visual** | **Callout value** | Color | `#252423` (Dark Charcoal) |
| **Visual** | **Callout value** | Display units | `Millions` |
| **Visual** | **Callout value** | Value decimal places | `0` |
| **Visual** | **Callout value** | Horizontal alignment | `Center` |
| **Visual** | **Label** | Toggle | **On** |
| **Visual** | **Label** | Text | Type `VERSAILLES` |
| **Visual** | **Label** | Font | `Segoe UI`, `12 pt`, Regular, `#252423` |
| **Visual** | **Label** | Position | `Above value` |
| **Visual** | **Label** | Spacing | `12 px` (creates breathing room between title and `57M`) |
| **Visual** | **Cards** | Background | **Off** |
| **Visual** | **Cards** | Border | **Off** |
| **General** | **Effects** | Background | **Off** |

#### 2. Create the Inline Variance Card (`+9%`)
1. Insert a second **Card (new)** visual and place it immediately to the right of `57M`.
2. Drag `[Sales Variance %]` into the **Data** field well.
3. Add the same visual-level filter (`Project Name` = `VERSAILLES`).
4. In the **Format visual** pane, apply these settings:
   - **Callout value**:
     - **Font**: `Segoe UI`, `14 pt`
     - **Horizontal alignment**: `Left`
     - **Color**: Click the **`fx`** (Conditional formatting) button next to Color:
       - **Format style**: `Field value`
       - **What field should we base this on?**: Select `[Variance Color]`
       - Click **OK**.
   - **Label**: Toggle **Off**.
   - **Cards** → **Background** & **Border**: Toggle **Off**.
   - **General** → **Effects** → **Background**: Toggle **Off**.
   - **Visual** → **Cards** → **Padding**: Set to `Narrow` or `Custom (0 px)` so you can position `+9%` snug next to `57M` along the same bottom baseline.

---

### Option B: Single-Card Reference Label Layout (Faster Maintenance)

> [!NOTE]
> If you prefer managing only **one visual per project** instead of two, you can use the **Reference label** feature inside the **Card (new)** visual. Note that native Reference Labels place `+9%` immediately *below* `57M` rather than to its right.

1. Select your primary `VERSAILLES` **Card (new)** visual.
2. Go to **Format visual** → **Reference label**.
3. Drag `[Sales Variance %]` into the **Add data** well.
4. In **Select series**, choose `Sales Variance %`:
   - **Title**: Toggle **Off**.
   - **Value**: Toggle **On**, set Font to `Segoe UI` (`13 pt`), and click **`fx`** next to **Color** → choose **Field value** → select `[Variance Color]`.
5. Expand **Divider** under **Reference label** and toggle it **Off**.
6. Set **Reference label** → **Background** to **Off**.

---

## Step 5: Duplicate and Align Across All 4 Projects

Once your `VERSAILLES` block looks right:

1. **Group Project 1:**
   - Hold `Ctrl` and select both the `57M` card and the `+9%` card.
   - Right-click → **Group** → **Group**.
   - In the **Selection** pane (**View** → **Selection**), rename this group to `KPI - Versailles`.

2. **Duplicate for Projects 2, 3, and 4:**
   - Select the `KPI - Versailles` group and press `Ctrl + C`, then `Ctrl + V` three times.
   - Rename the three new groups in the Selection pane to:
     - `KPI - Eminent`
     - `KPI - Dream House`
     - `KPI - Flight`

3. **Update Filters and Labels for Each Project:**
   - **Project 2 (`EMINENT`)**:
     - Select the sales card inside `KPI - Eminent`, change **Label** → **Text** to `EMINENT`, and change the visual filter to `EMINENT`.
     - Select the variance card inside `KPI - Eminent` and change the visual filter to `EMINENT` (it will automatically turn red for `-4%`).
   - **Project 3 (`DREAM HOUSE`)**:
     - Update the Label text to `DREAM HOUSE` and both visual filters to `DREAM HOUSE`.
   - **Project 4 (`FLIGHT`)**:
     - Update the Label text to `FLIGHT` and both visual filters to `FLIGHT`.

4. **Align and Distribute Evenly:**
   - Hold `Ctrl` and select all four project groups (`KPI - Versailles`, `KPI - Eminent`, `KPI - Dream House`, `KPI - Flight`).
   - Go to the **Format** contextual ribbon at the top:
     1. Click **Align** → **Align middle** (ensures all four sit on the exact same horizontal row).
     2. Click **Align** → **Distribute horizontally** (ensures equal spacing between all four columns).

---

## Step 6: Final Grouping & Layer Order

1. Open the **Selection** pane (**View** → **Selection**).
2. Verify the top-to-bottom layer order (items at the top of the list sit in front):
   - `KPI - Flight`
   - `KPI - Dream House`
   - `KPI - Eminent`
   - `KPI - Versailles`
   - `Header Text Box (Sales by project, $)`
   - `Rounded Rectangle Background` (must be below the KPI cards so it doesn't block hover interactions or text)
3. Select all 6 items in the Selection pane, right-click, and select **Group** → **Group**. Name the master group `Sales by Project Banner`.
   - *(If you used **Option 1B** to insert a standalone building image on the canvas, keep that image outside or at the very bottom of the Selection pane below `Sales by Project Banner`.)*
