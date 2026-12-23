package tour;

import java.util.List;

/** The tags shown on a listing. */
public class Tags {
    /** The tags that fit beside the title. */
    public static List<String> firstTwo(List<String> tags) {
        return tags.subList(0, Math.min(2, tags.size()));
    }
}
