import java.util.List;

public class JavaSimpleGrades {

    public static double avg(List<Integer> l) {
        int t = 0;
        for (int i = 0; i < l.size(); i++) {
            t = t + l.get(i);
        }
        return t / l.size();
    }

    public static String grade(double s) {
        if (s >= 90) {
            return "A";
        } else if (s >= 75) {
            return "B";
        } else if (s >= 50) {
            return "C";
        }
        return "F";
    }
}
